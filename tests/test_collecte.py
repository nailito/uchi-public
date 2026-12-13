from collections import deque
from contextlib import redirect_stderr, redirect_stdout
import fcntl
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import actualiser
import suivi_releves
import voies_paris


def page(number, total_pages, total_offers, *offers, observed_at="2026-11-29T12:00:00Z"):
    props = {
        "citySlug": "paris", "currentPage": number, "totalPages": total_pages,
        "config": {"urlSegment": "location", "housingUrlSegment": "appartement"},
        "stats": {"totalOffers": total_offers, "observedAt": observed_at},
        "offers": [offer if isinstance(offer, dict) else
                   {"provider": "foncia", "provider_offer_id": offer, "subject": "Studio"}
                   for offer in offers],
    }
    payload = json.dumps(["$", "component", None, props], separators=(",", ":"))
    chunk = json.dumps([1, "1:" + payload + "\n"])
    return f"<script>self.__next_f.push({chunk})</script>"


class CollecteTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup((directory := TemporaryDirectory()).cleanup)
        self.directory = Path(directory.name)
        self.principal = self.directory / "catalogue.js"
        self.sample = self.directory / "catalogue-echantillon.js"
        self.principal.write_text(
            'window.CATALOGUE = {"asOf":"2026-11-28","listings":[{"id":"archive"}]};\n', encoding="utf-8"
        )
        self.previous = self.principal.read_bytes()

    def test_type_annonceur_casanea(self):
        examples = (
            ("paruvendu", "Particulier", None, "particulier"),
            ("paruvendu", "PRIMAS IMMOBILIER", None, "professionnel"),
            ("paruvendu", "123loger.com", None, None),
            ("lefigaroimmo", "lefigaroimmo", "https://immobilier.lefigaro.fr/annonces/test", None),
            ("foncia", "foncia", None, None),
            ("laforet", "laforet", "https://www.laforet.com/agence-immobiliere/paris/louer/paris/studio", "professionnel"),
        )
        for provider, advertiser, url, expected in examples:
            with self.subTest(provider=provider, advertiser=advertiser):
                item = actualiser.listing({"provider": provider, "provider_offer_id": "1",
                                           "source": advertiser, "url": url}, {})
                self.assertEqual(item["advertiserType"], expected)

    def run_cli(self, responses, *args):
        queue = deque(responses)

        def loader(number):
            self.assertTrue(queue, f"Lecture imprévue de la page {number}")
            expected, response = queue.popleft()
            self.assertEqual(number, expected)
            if isinstance(response, Exception):
                raise response
            return response

        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = actualiser.main(args, loader=loader, delay=0, directory=self.directory)
        self.assertFalse(queue, "Toutes les pages de la recette doivent être lues")
        return code, stdout.getvalue(), stderr.getvalue()

    def test_recette_catalogue_complet_puis_echantillon_et_panne(self):
        first = page(1, 2, 3, "a", "b")
        second = page(2, 2, 3, "c")
        code, stdout, stderr = self.run_cli([(1, first), (2, second), (1, first)])
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("Catalogue complet actualisé", stdout)
        self.assertIn("2/2 pages lues, 3 fiches uniques, 3 fiches annoncées", stdout)
        self.assertIn(f"du 2026-11-29 disponible à {self.principal}", stdout)
        complete = self.principal.read_bytes()
        self.assertNotEqual(complete, self.previous)
        self.assertEqual(len(actualiser.read_catalogue(self.principal)["listings"]), 3)

        code, stdout, stderr = self.run_cli([(1, first)], "--pages", "1")
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("Échantillon enregistré", stdout)
        self.assertIn(f"du 2026-11-29 disponible à {self.sample}", stdout)
        self.assertEqual(len(actualiser.read_catalogue(self.sample)["listings"]), 2)
        self.assertEqual(self.principal.read_bytes(), complete)

        code, stdout, stderr = self.run_cli([(1, first), (2, OSError("panne simulée"))])
        self.assertEqual(code, 1)
        self.assertIn("panne simulée", stderr)
        self.assertIn("1/2 pages lues, 2 fiches uniques, 3 fiches annoncées", stdout)
        self.assertIn(f"du 2026-11-29 disponible à {self.principal}", stdout)
        self.assertEqual(self.principal.read_bytes(), complete)

    def test_preparation_pietonne_pendant_la_publication_du_releve_complet(self):
        assets = self.directory / "assets"
        assets.mkdir()
        (assets / "marche-metro.osm.pbf").touch()
        (assets / "marche-metro-idfm.json.gz").touch()
        cache = assets / "marche-metro.js"
        prefix = actualiser.marche_locale.ROUTE_PREFIX
        offer = {"provider": "foncia", "provider_offer_id": "precise", "subject": "Studio",
                 "latitude": 48.85, "longitude": 2.34, "exact_position": True}
        first = page(1, 2, 2, offer)
        second = page(2, 2, 2, "approx")
        responses = [(1, first), (2, second), (1, first)]

        def recalculate(command, *, check):
            self.assertTrue(check)
            self.assertEqual(self.principal.read_bytes(), self.previous)
            staged = actualiser.read_catalogue(Path(command[-1]))
            self.assertEqual(staged["tracking"]["newIds"], ["foncia/precise", "foncia/approx"])
            self.assertEqual(Path(command[-3]), self.principal)
            self.assertEqual(Path(command[command.index("--sortie") + 1]), cache)
            # Un raccordement impossible est aussi un calcul terminé pour cette position.
            cache.write_text(prefix + json.dumps({"routes": {"488500000,23400000": []}}) + ";\n", encoding="utf-8")

        with patch("marche_locale.preparation_command", return_value=["preparer"]), \
                patch("marche_locale.subprocess.run", side_effect=recalculate) as worker:
            self.assertEqual(self.run_cli([(1, first)], "--pages", "1")[0], 0)
            self.assertEqual(self.run_cli([(1, first), (2, OSError("panne"))])[0], 1)
            worker.assert_not_called()
            self.assertEqual(self.run_cli(responses)[0], 0)
            worker.assert_called_once()
            self.assertEqual(self.run_cli(responses)[0], 0)
            worker.assert_called_once()

    def test_une_panne_du_calcul_pieton_conserve_le_cache_et_permet_de_relancer(self):
        cache = self.directory / "assets" / "marche-metro.js"
        cache.parent.mkdir()
        payload = actualiser.marche_locale.ROUTE_PREFIX + '{"routes":{"488500000,23400000":[]}};\n'
        cache.write_text(payload, encoding="utf-8")
        responses = [(1, page(1, 1, 1, "a"))]
        with patch("marche_locale.refresh", side_effect=[OSError("moteur indisponible"), None]) as refresh:
            code, _, stderr = self.run_cli(responses)
            self.assertEqual(code, 0)
            self.assertIn("Temps de marche non recalculés", stderr)
            complete = self.principal.read_bytes()
            self.assertNotEqual(complete, self.previous)
            self.assertEqual(cache.read_text(encoding="utf-8"), payload)
            self.assertEqual(self.run_cli(responses)[0], 0)
            self.assertEqual(self.principal.read_bytes(), complete)
            self.assertEqual(refresh.call_count, 2)

    def test_suivi_du_releve_et_relance_identique(self):
        def studio(identity, amount, charges):
            return {"provider": "foncia", "provider_offer_id": identity, "subject": "Studio",
                    "price": amount, "body": f"Loyer mensuel : {amount} € {charges}."}

        reference = page(1, 1, 3, studio("baisse", 950, "CC"), studio("charges", 920, "CC"), "reparait")
        baseline = actualiser.snapshot(loader=lambda _: reference, delay=0)
        self.principal.write_text(actualiser.CATALOGUE_PREFIX + json.dumps(baseline) + ";\n", encoding="utf-8")

        observed_at = "2026-11-30T12:00:00Z"
        rent_changes = (studio("baisse", 875, "CC"), studio("charges", 850, "HC"))
        first = page(1, 2, 3, *rent_changes, observed_at=observed_at)
        second = page(2, 2, 3, "nouvelle", observed_at=observed_at)
        responses = [(1, first), (2, second), (1, first)]
        code, stdout, stderr = self.run_cli(responses)
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("1 nouveauté(s), 1 baisse(s) de loyer", stdout)
        tracking = actualiser.read_catalogue(self.principal)["tracking"]
        self.assertEqual(tracking["newIds"], ["foncia/nouvelle"])
        self.assertEqual(tracking["rentDropIds"], ["foncia/baisse"])
        drops = {"foncia/baisse": {"previousAmount": 950, "amount": 875, "previousAsOf": "2026-11-29",
                                  "status": "CC", "scope": "whole"}}
        self.assertEqual(tracking["rentDrops"], drops)
        self.assertEqual(tracking["firstSeen"]["foncia/baisse"], baseline["observedAt"])
        complete = self.principal.read_bytes()

        code, stdout, stderr = self.run_cli([(1, first), (2, OSError("panne simulée"))])
        self.assertEqual(code, 1)
        self.assertIn("panne simulée", stderr)
        self.assertIn("1 nouveauté(s), 1 baisse(s) de loyer", stdout)
        self.assertEqual(self.principal.read_bytes(), complete)

        code, stdout, stderr = self.run_cli(responses)
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("1 nouveauté(s), 1 baisse(s) de loyer", stdout)
        self.assertEqual(self.principal.read_bytes(), complete)

        later = page(1, 1, 4, *rent_changes, "nouvelle", "reparait", observed_at="2026-12-01T12:00:00Z")
        self.assertEqual(self.run_cli([(1, later)])[0], 0)
        tracking = actualiser.read_catalogue(self.principal)["tracking"]
        self.assertEqual(tracking["newIds"], [])
        self.assertEqual(tracking["rentDropIds"], [])
        self.assertEqual(tracking["rentDrops"], drops)
        self.assertEqual(tracking["firstSeen"]["foncia/reparait"], baseline["observedAt"])

    def test_premier_releve_sans_catalogue_sert_de_reference(self):
        self.principal.unlink()
        self.assertEqual(self.run_cli([(1, page(1, 1, 1, "depart"))])[0], 0)
        catalogue = actualiser.read_catalogue(self.principal)
        observations = {"foncia/depart": catalogue["observedAt"]}
        self.assertEqual(catalogue["tracking"], {"firstSeen": observations, "lastSeen": observations, "unavailable": {},
                                                 "firstPublished": {}, "newIds": [], "rentDropIds": [], "rentDrops": {}})

    def test_derniere_observation_apres_panne_absence_et_retour(self):
        identity = "foncia/suivie"

        def responses(day, *first_ids):
            observed_at = f"2026-12-{day:02d}T12:00:00+01:00"
            count = len(first_ids) + 1
            first = page(1, 2, count, *first_ids, observed_at=observed_at)
            second = page(2, 2, count, "autre", observed_at=observed_at)
            return [(1, first), (2, second), (1, first)]

        self.assertEqual(self.run_cli(responses(1, "suivie", "temoin"))[0], 0)
        first = actualiser.read_catalogue(self.principal)["observedAt"]
        self.assertEqual(self.run_cli(responses(2, "suivie", "temoin"))[0], 0)
        present = actualiser.read_catalogue(self.principal)
        last = present["observedAt"]
        self.assertEqual(present["tracking"]["firstSeen"][identity], first)
        self.assertEqual(present["tracking"]["lastSeen"][identity], last)
        self.assertNotIn(identity, present["tracking"]["unavailable"])

        third = responses(3, "temoin")
        previous = self.principal.read_bytes()
        self.assertEqual(self.run_cli([third[0], (2, OSError("panne simulée"))])[0], 1)
        self.assertEqual(self.principal.read_bytes(), previous)
        self.assertEqual(self.run_cli(third[:1], "--pages", "1")[0], 0)
        self.assertEqual(self.principal.read_bytes(), previous)

        self.assertEqual(self.run_cli(third)[0], 0)
        absent = actualiser.read_catalogue(self.principal)
        self.assertEqual(absent["tracking"]["unavailable"][identity], "absent")
        self.assertEqual(absent["tracking"]["firstSeen"][identity], first)
        self.assertEqual(absent["tracking"]["lastSeen"][identity], last)
        self.assertNotIn(identity, [item["id"] for item in absent["listings"]])

        self.assertEqual(self.run_cli(responses(4, "suivie", "temoin"))[0], 0)
        returned = actualiser.read_catalogue(self.principal)
        self.assertEqual(returned["tracking"]["firstSeen"][identity], first)
        self.assertEqual(returned["tracking"]["lastSeen"][identity], returned["observedAt"])
        self.assertNotIn(identity, returned["tracking"]["unavailable"])
        self.assertNotIn(identity, returned["tracking"]["newIds"])
        self.assertEqual([item["id"] for item in returned["listings"]].count(identity), 1)

    def test_baisse_sur_des_loyers_de_meme_nature(self):
        old = {"priceScope": "whole", "rentIncludingCharges": 1020, "rentExcludingCharges": 900}
        cases = [
            ({"rentIncludingCharges": 1020, "rentExcludingCharges": 875}, None),
            ({"rentIncludingCharges": 990, "rentExcludingCharges": 875}, (990, 1020, "CC")),
            ({"price": 900, "chargeStatus": "HC"}, None),
            ({"price": 875, "chargeStatus": "HC"}, (875, 900, "HC")),
            ({"price": 875}, None),
            ({"priceScope": "room", "rentIncludingCharges": 875}, None),
        ]
        for item, expected in cases:
            with self.subTest(item=item):
                drop = actualiser.rent_drop({"priceScope": "whole", **item}, old, "2026-11-29")
                if expected is None:
                    self.assertIsNone(drop)
                else:
                    self.assertEqual((drop["amount"], drop["previousAmount"], drop["status"]), expected)

    def test_echantillon_avec_limite_superieure_au_total(self):
        code, _, stderr = self.run_cli([
            (1, page(1, 2, 3, "a", "b")), (2, page(2, 2, 3, "c")),
        ], "--pages", "100")
        self.assertEqual((code, stderr), (0, ""))
        sample = actualiser.read_catalogue(self.sample)
        self.assertIs(sample["sample"], True)
        self.assertEqual(sample["pagesFetched"], 2)
        self.assertEqual(len(sample["listings"]), 3)
        self.assertEqual(self.principal.read_bytes(), self.previous)

    def test_nombre_de_pages_variable_puis_reconciliation(self):
        first = page(1, 2, 3, "a", "b")
        code, stdout, stderr = self.run_cli([
            (1, page(1, 3, 5, "obsolète", "a")), (2, page(2, 2, 3, "c")),
            (1, first), (2, page(2, 2, 3, "c")), (1, first),
        ])
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("Bilan de la deuxième tentative", stdout)
        self.assertEqual([item["id"] for item in actualiser.read_catalogue(self.principal)["listings"]],
                         ["foncia/a", "foncia/b", "foncia/c"])

    def test_totaux_instables_sur_les_deux_tentatives(self):
        for changed_pages, changed_total in ((2, 3), (3, 5)):
            with self.subTest(changed_pages=changed_pages, changed_total=changed_total):
                responses = [(1, page(1, 3, 6, "a", "b")),
                             (2, page(2, changed_pages, changed_total, "c", "d"))]
                code, stdout, stderr = self.run_cli(responses * 2)
                self.assertEqual(code, 1)
                self.assertIn("Les totaux ont changé", stderr)
                self.assertIn("Bilan de la deuxième tentative", stdout)
                self.assertEqual(self.principal.read_bytes(), self.previous)

    def test_fiche_repetee_et_couverture_insuffisante(self):
        responses = [(1, page(1, 2, 3, "a", "b")), (2, page(2, 2, 3, "b"))]
        code, stdout, stderr = self.run_cli(responses * 2)
        self.assertEqual(code, 1)
        self.assertIn("diffère du total annoncé", stderr)
        self.assertIn("2/2 pages lues, 2 fiches uniques, 3 fiches annoncées", stdout)
        self.assertEqual(self.principal.read_bytes(), self.previous)

    def test_index_modifie_meme_si_les_totaux_coincident(self):
        responses = [(1, page(1, 2, 3, "a", "b")), (2, page(2, 2, 3, "c")),
                     (1, page(1, 2, 3, "d", "b"))]
        code, _, stderr = self.run_cli(responses * 2)
        self.assertEqual(code, 1)
        self.assertIn("La première page a changé", stderr)
        self.assertEqual(self.principal.read_bytes(), self.previous)

    def test_catalogue_vide_explicitement_annonce(self):
        code, _, stderr = self.run_cli([(1, page(1, 1, 0))])
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(actualiser.read_catalogue(self.principal)["listings"], [])

    def test_echec_du_remplacement_atomique(self):
        with patch("actualiser.os.replace", side_effect=OSError("écriture indisponible")):
            code, _, stderr = self.run_cli([(1, page(1, 1, 1, "a"))])
        self.assertEqual(code, 1)
        self.assertIn("écriture indisponible", stderr)
        self.assertEqual(self.principal.read_bytes(), self.previous)
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()),
                         [".actualisation.lock", ".catalogue.js.lock", "catalogue.js"])

    def test_observation_anterieure_au_catalogue_historique(self):
        earlier = page(1, 1, 1, "a", observed_at="2026-11-27T13:00:00Z")
        code, stdout, stderr = self.run_cli([(1, earlier)])
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("Le dernier relevé enregistré est conservé", stdout)
        self.assertEqual(self.principal.read_bytes(), self.previous)

    def test_observation_anterieure_le_meme_jour(self):
        later = page(1, 1, 1, "a", observed_at="2026-11-29T13:00:00Z")
        earlier = page(1, 1, 1, "b", observed_at="2026-11-29T12:00:00Z")
        self.assertEqual(self.run_cli([(1, later)])[0], 0)
        complete = self.principal.read_bytes()
        code, stdout, stderr = self.run_cli([(1, earlier)])
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("Le dernier relevé enregistré est conservé", stdout)
        self.assertEqual(self.principal.read_bytes(), complete)

    def test_releve_commence_avant_celui_deja_enregistre(self):
        older = actualiser.snapshot(loader=lambda _: page(1, 1, 1, "a"), delay=0)
        newer = actualiser.snapshot(loader=lambda _: page(1, 1, 1, "b"), delay=0)
        self.assertTrue(actualiser.save(newer, self.directory))
        complete = self.principal.read_bytes()
        self.assertFalse(actualiser.save(older, self.directory))
        self.assertEqual(self.principal.read_bytes(), complete)

    def test_ecritures_simultanees_dans_deux_processus(self):
        program = '''
import json
from pathlib import Path
import sys
from unittest.mock import patch
import actualiser

directory, marker = map(Path, sys.argv[1:3])
lock = actualiser.fcntl.flock
def mark_lock_attempt(fd, operation):
    marker.touch()
    lock(fd, operation)

with patch("actualiser.fcntl.flock", side_effect=mark_lock_attempt):
    print(actualiser.save(json.loads(sys.argv[3]), directory))
'''
        older = actualiser.snapshot(loader=lambda _: page(1, 1, 1, "a"), delay=0)
        newer = actualiser.snapshot(loader=lambda _: page(1, 1, 1, "b"), delay=0)
        markers = [self.directory / name for name in ("ancien-prêt", "nouveau-prêt")]
        processes = []
        try:
            with (self.directory / ".catalogue.js.lock").open("a") as held_lock:
                fcntl.flock(held_lock, fcntl.LOCK_EX)
                for marker, catalogue in zip(markers, [older, newer]):
                    processes.append(subprocess.Popen(
                        [sys.executable, "-B", "-c", program, str(self.directory), str(marker), json.dumps(catalogue)],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    ))
                deadline = time.monotonic() + 5
                while not all(marker.exists() for marker in markers):
                    self.assertLess(time.monotonic(), deadline, "Les deux écritures doivent atteindre le verrou")
                    time.sleep(0.01)
                self.assertEqual(self.principal.read_bytes(), self.previous)
            for process in processes:
                _, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0, stderr)
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.communicate()
        saved = actualiser.read_catalogue(self.principal)
        self.assertEqual(saved.pop("tracking")["newIds"], ["foncia/b"])
        self.assertEqual(saved, newer)


class ControleListesPiecesTest(unittest.TestCase):
    """Les listes T1 à T5 servent de recoupement au total de la liste principale."""

    def setUp(self):
        self.addCleanup((directory := TemporaryDirectory()).cleanup)
        self.directory = Path(directory.name)

    def relever(self, totaux_pieces, *args):
        lus = []

        def room_loader(slug):
            lus.append(slug)
            total = totaux_pieces[slug]
            if isinstance(total, Exception):
                raise total
            return page(1, 1, total)

        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = actualiser.main(list(args), loader=lambda n: page(n, 1, 2, "a", "b"), delay=0,
                                   directory=self.directory, room_loader=room_loader)
        return code, stdout.getvalue(), stderr.getvalue(), lus

    def suivi(self):
        return suivi_releves.lire_journal(self.directory)["casanea"]

    def test_alerte_si_les_listes_par_pieces_depassent_le_total(self):
        totaux = {"t1": 1, "t2": 1, "t3": 1, "t4": 0, "t5": 0}
        code, stdout, stderr, lus = self.relever(totaux)
        self.assertEqual(code, 0)
        self.assertEqual(lus, ["t1", "t2", "t3", "t4", "t5"])
        self.assertIn("3 annonces dans les listes T1 à T5 pour 2 annoncées", stderr)
        suivi = self.suivi()
        self.assertIn("successAt", suivi)
        self.assertIn("3 annonces dans les listes T1 à T5 pour 2 annoncées", suivi["warning"])
        self.assertEqual(len(actualiser.read_catalogue(self.directory / "catalogue.js")["listings"]), 2)

    def test_aucune_alerte_quand_les_listes_restent_dans_le_total(self):
        code, stdout, stderr, _ = self.relever({"t1": 1, "t2": 1, "t3": 0, "t4": 0, "t5": 0})
        self.assertEqual((code, stderr), (0, ""))
        self.assertNotIn("warning", self.suivi())

    def test_une_panne_du_controle_laisse_le_releve_reussi(self):
        totaux = {"t1": 1, "t2": OSError("panne simulée"), "t3": 0, "t4": 0, "t5": 0}
        code, stdout, stderr, _ = self.relever(totaux)
        self.assertEqual(code, 0)
        self.assertIn("Contrôle des listes T1 à T5 impossible", stderr)
        self.assertNotIn("warning", self.suivi())

    def test_un_echantillon_ne_lance_pas_le_controle(self):
        code, _, _, lus = self.relever({}, "--pages", "1")
        self.assertEqual((code, lus), (0, []))


class CalculPietonDesVoiesTest(unittest.TestCase):
    """Le calcul piéton est relancé quand une voie de chambre manque dans le cache."""

    def setUp(self):
        self.addCleanup((directory := TemporaryDirectory()).cleanup)
        self.directory = Path(directory.name)
        assets = self.directory / "assets"
        assets.mkdir()
        (assets / "marche-metro.osm.pbf").touch()
        (assets / "marche-metro-idfm.json.gz").touch()
        index = {"streets": [["Rue Test", "75018", 48890000, 2350000, [1, 0, 0, 9, 900, 0]]]}
        (assets / "adresses-paris.js").write_text("window.UchiAdressesParis=" + json.dumps(index) + ";\n",
                                                  encoding="utf-8")
        self.cache = assets / "marche-metro.js"
        self.listings = [
            {"id": "precise", "exact": True, "lat": 48.85, "lon": 2.34},
            {"id": "rue", "exact": False, "locationPrecision": "street", "street": "75018|Rue Test",
             "lat": 48.89, "lon": 2.35, "postalCode": "75018"},
        ]

    def calcul(self, streets):
        contenu = {"routes": {"488500000,23400000": []}, "streets": streets}
        self.cache.write_text(actualiser.marche_locale.ROUTE_PREFIX + json.dumps(contenu) + ";\n", encoding="utf-8")
        with patch("marche_locale.preparation_command", return_value=["preparer"]), \
                patch("marche_locale.subprocess.run") as worker:
            actualiser.marche_locale.refresh(self.directory, None, self.listings)
        return worker

    def test_une_voie_nouvelle_relance_le_calcul_pieton(self):
        self.calcul({}).assert_called_once()

    def test_voie_deja_calculee_ne_relance_pas(self):
        self.calcul({"75018|Rue Test": ["488900000,23500000"]}).assert_not_called()

INDEX_CASANEA = {"streets": [["Boulevard Voltaire", "75011", 48858000, 2378000, []],
                             ["Rue Oberkampf", "75011", 48865000, 2375000, []]]}


def offre(exacte, corps):
    return {"provider": "lefigaroimmo", "provider_offer_id": "1", "subject": "Studio", "body": corps,
            "zipcode": "75011", "latitude": 48.859, "longitude": 2.38, "exact_position": exacte}


class RueCiteeCasaneaTest(unittest.TestCase):
    def setUp(self):
        self.repertoire = voies_paris.repertoire_voies(INDEX_CASANEA)

    def test_annonce_approximative_rattachee_a_la_premiere_rue_citee(self):
        item = actualiser.listing(offre(False, "Au calme, rue Oberkampf, à deux pas du bd Voltaire."), {},
                                  self.repertoire)
        self.assertEqual((item["street"], item["streetSource"], item["locationPrecision"], item["exact"],
                          item["lat"], item["lon"]),
                         ("75011|Rue Oberkampf", "description", "street", False, 48.865, 2.375))

    def test_position_exacte_ou_sans_rue_citee_inchangee(self):
        for exacte, corps in ((True, "Rue Oberkampf."), (False, "Proche de toutes commodités.")):
            item = actualiser.listing(offre(exacte, corps), {}, self.repertoire)
            self.assertNotIn("street", item)
            self.assertEqual((item["lat"], item["lon"]), (48.859, 2.38))
        self.assertNotIn("street", actualiser.listing(offre(False, "Rue Oberkampf."), {}))

    def test_releve_complet_avec_l_index_du_dossier(self):
        with TemporaryDirectory() as dossier:
            dossier = Path(dossier)
            (dossier / "assets").mkdir()
            (dossier / "assets" / "adresses-paris.js").write_text(
                "window.UchiAdressesParis=" + json.dumps(INDEX_CASANEA) + ";\n", encoding="utf-8")
            html = page(1, 1, 1, offre(False, "Studio rue Oberkampf."))
            with patch("marche_locale.refresh"), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                actualiser.main([], loader=lambda _: html, delay=0, directory=dossier)
            catalogue = actualiser.read_catalogue(dossier / "catalogue.js")
            self.assertEqual(catalogue["listings"][0]["street"], "75011|Rue Oberkampf")


if __name__ == "__main__":
    unittest.main()
