from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from http.client import IncompleteRead
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import actualiser
import scrapper
from test_collecte import page


def result(token, category="colocations", city="Paris", kind="flatshare"):
    return {"url_token": token, "listing_type": kind, "address_city": city,
            "relative_url": f"/{category}/fr/ile-de-france/{city.lower()}/a/{token}"}


class Session:
    def __init__(self, rows, error=None):
        self.rows = rows
        self.error = error
        self.offsets = []
        self.opened = []
        self.windows = []

    def rechercher(self, offset, jours):
        self.offsets.append(offset)
        self.windows.append(jours)
        if self.error == offset:
            raise scrapper.Erreur("panne simulée")
        return {"results_count": len(self.rows), "batch_size": 2, "results": self.rows[offset:offset + 2]}

    def fiche(self, path):
        row = next(row for row in self.rows if row["relative_url"] == path)
        self.opened.append(row["url_token"])
        if self.error == row["url_token"]:
            raise scrapper.Erreur("fiche illisible")
        return {**row, "address_postal_code": "75018"}


INDEX_RUES = {"streets": [
    ["Rue Ganneron", "75018", 48887000, 2328000, [1, 0, 0, 99, 2000, 0]],
    ["Rue Lecourbe", "75015", 48840000, 2300000, [1, 0, 0]],
    ["Rue Lecourbe", "75018", 48890000, 2350000, [1, 0, 0]],
]}


def fiche(rue, code_postal, latitude, longitude):
    return {"url_token": "abc123", "listing_type": "flatshare", "address_street": rue,
            "address_postal_code": code_postal, "latitude": latitude, "longitude": longitude,
            "description": "Chambre lumineuse.", "cost_total_rent": 700, "room_surface": 12}


def collect(session, days=1, pages=None, limit=0):
    return scrapper.collecter(session, pages, days, False, limit, set(), True, None)


class ColocsTest(unittest.TestCase):
    def test_type_annonceur_colocs(self):
        for compte, nom, expected in (("professional", "Citydays", "professionnel"),
                                      ("offering", None, "particulier"),
                                      (None, None, None)):
            with self.subTest(compte=compte):
                raw = {**result("a"), "company_name": nom,
                       "user": {"account_type": compte, "first_name": "Prénom"}}
                self.assertEqual(scrapper.fiche_vers_liste(raw, None)["advertiserType"], expected)
        raw = {**result("a"), "identity": "coliving_agency"}
        self.assertEqual(scrapper.fiche_vers_liste(raw, None)["advertiserType"], "professionnel")

    def test_pagination_et_perimetre(self):
        rows = [result("a"), result("b", "chambres-chez-l-habitant", kind="homestay"),
                result("c", city="Aubervilliers"), result("d", "locations", kind="rental"), result("e")]
        session = Session(rows)
        listings, proof = collect(session)
        self.assertEqual(session.offsets, [0, 2, 4])
        self.assertEqual(session.opened, ["a", "b", "e"])
        self.assertEqual([x["id"] for x in listings], ["lacartedescolocs/" + k for k in ("a", "b", "e")])
        self.assertFalse(proof["complet"])
        self.assertTrue(collect(Session(rows), days=None)[1]["complet"])
        self.assertFalse(collect(Session(rows), days=None, pages=2)[1]["complet"])
        self.assertFalse(collect(Session(rows), days=None, limit=1)[1]["complet"])
        with self.assertRaisesRegex(scrapper.Erreur, "répété"):
            collect(Session(rows + [rows[0]]))

    def test_rue_et_chambres_a_prix_et_surfaces_distincts(self):
        index = {"streets": [["Rue Exemple", "75018", 48881000, 2341000, ["6", 0, 0]]]}
        raw = {
            "url_token": "demo01", "listing_type": "flatshare", "address_street": "Rue Exemple",
            "address_postal_code": "75001", "description": "Chambre au 6 Rue Exemple, 75018 Paris.",
            "lodging_surface": 62, "room_surface": 15,
            "rooms": [
                {"cost_total_rent": 840, "cost_rent": 780, "cost_charges": 60, "surface": 10,
                 "is_available": False, "availability": "2026-12-26"},
                {"cost_total_rent": 1300, "cost_rent": 850, "cost_charges": 450, "surface": 15,
                 "is_available": True},
            ],
        }
        item = scrapper.fiche_vers_liste(raw, index)
        self.assertEqual((item["id"], item["price"], item["priceScope"], item["chargeStatus"],
                          item["monthlyCharges"], item["privateArea"], item["exact"], item["postalCode"]),
                         ("lacartedescolocs/demo01", 840, "room", "CC", 60, 10, True, "75018"))
        self.assertEqual(item["street"], "75018|Rue Exemple")
        raw.update({"rooms": [], "room_surface": None, "cost_total_rent": 650, "cost_rent": 650,
                    "cost_charges": 0, "address_postal_code": "75018", "description": "Proche du métro."})
        item = scrapper.fiche_vers_liste(raw, index)
        self.assertEqual((item["price"], item["chargeStatus"], item["monthlyCharges"], item["privateArea"],
                          item["exact"], item["locationPrecision"]), (650, None, None, None, False, "street"))
        self.assertEqual(item["street"], "75018|Rue Exemple")

    def test_rue_retrouvee_malgre_le_code_postal_du_site(self):
        item = scrapper.fiche_vers_liste(fiche("Rue Ganneron", "75001", 48.8881, 2.3282), INDEX_RUES)
        self.assertEqual((item["postalCode"], item["street"], item["locationPrecision"], item["exact"],
                          item["lat"], item["lon"]),
                         ("75018", "75018|Rue Ganneron", "street", False, 48.887, 2.328))

    def test_rue_homonyme_attribuee_a_la_plus_proche(self):
        item = scrapper.fiche_vers_liste(fiche("Rue Lecourbe", "75001", 48.8901, 2.3501), INDEX_RUES)
        self.assertEqual((item["postalCode"], item["street"]), ("75018", "75018|Rue Lecourbe"))

    def test_rue_trop_loin_reste_approximative(self):
        item = scrapper.fiche_vers_liste(fiche("Rue Lecourbe", "75001", 48.8650, 2.3250), INDEX_RUES)
        self.assertEqual((item["postalCode"], item["street"], item["locationPrecision"], item["lat"], item["lon"]),
                         ("75001", None, "approximate", 48.865, 2.325))

    def test_code_postal_du_site_contredit_par_une_homonyme_proche(self):
        item = scrapper.fiche_vers_liste(fiche("Rue Lecourbe", "75015", 48.8901, 2.3501), INDEX_RUES)
        self.assertEqual((item["postalCode"], item["street"]), ("75018", "75018|Rue Lecourbe"))

    def test_code_postal_du_site_garde_sans_homonyme_proche(self):
        item = scrapper.fiche_vers_liste(fiche("Rue Lecourbe", "75015", 48.8650, 2.3250), INDEX_RUES)
        self.assertEqual((item["postalCode"], item["street"]), ("75015", "75015|Rue Lecourbe"))

    def test_releve_recent_complet_et_retour(self):
        now = datetime.now(scrapper.PARIS)
        rows = [result("a"), result("b")]
        initial = scrapper.fusionner(None, *collect(Session(rows)), now)
        recent = scrapper.fusionner(initial, *collect(Session(rows[:1])), now + timedelta(hours=1))
        history = recent["tracking"]
        self.assertEqual(len(recent["listings"]), 2)
        self.assertEqual(history["unavailable"], {})
        self.assertEqual(history["lastSeen"]["lacartedescolocs/b"], now.isoformat())
        complete = scrapper.fusionner(recent, *collect(Session(rows[:1]), days=None), now + timedelta(hours=2))
        self.assertEqual(complete["tracking"]["unavailable"], {"lacartedescolocs/b": "absent"})
        returned = scrapper.fusionner(complete, *collect(Session(rows)), now + timedelta(hours=3))
        self.assertEqual(len(returned["listings"]), 2)
        self.assertEqual(returned["tracking"]["firstSeen"], initial["tracking"]["firstSeen"])
        self.assertEqual(returned["tracking"]["newIds"], [])
        self.assertEqual(returned["tracking"]["unavailable"], {})

    def test_rejouer_la_commande_et_isoler_les_pannes(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            directory = Path(tmp)
            main, sidecar = directory / "catalogue.js", directory / "catalogue-colocs.js"
            seed = [result("demo01")]
            rows = [*seed, result("a"), result("b")]
            scrapper.enregistrer(sidecar, *collect(Session(seed)), datetime.now(scrapper.PARIS) - timedelta(days=1))

            def run(observed, failure_colocs=None, failure_casanea=False):
                def casanea(_):
                    if failure_casanea:
                        raise OSError("panne Casanea")
                    return page(1, 1, 1, observed, observed_at=f"2026-12-03T1{observed}:00:00Z")

                def colocs(*_):
                    return collect(Session(rows, failure_colocs))

                return actualiser.main([], loader=casanea, delay=0, directory=directory, colocs_loader=colocs)

            self.assertEqual(run("0"), 0)
            first = scrapper.lire_catalogue(sidecar)
            self.assertEqual(len(first["listings"]), 3)
            self.assertEqual(first["tracking"]["newIds"], ["lacartedescolocs/a", "lacartedescolocs/b"])
            self.assertNotIn("firstFullWatchAt", first)
            self.assertEqual(run("0"), 0)
            replay = scrapper.lire_catalogue(sidecar)
            self.assertEqual(len(replay["listings"]), 3)
            self.assertEqual(replay["tracking"]["firstSeen"], first["tracking"]["firstSeen"])
            self.assertEqual(replay["tracking"]["newIds"], [])
            before = sidecar.read_bytes()
            self.assertEqual(run("1", failure_colocs=2), 1)
            self.assertEqual(sidecar.read_bytes(), before)
            self.assertEqual(actualiser.read_catalogue(main)["listings"][0]["id"], "foncia/1")
            self.assertEqual(run("2", failure_colocs="b"), 1)
            self.assertEqual(sidecar.read_bytes(), before)
            self.assertEqual(actualiser.read_catalogue(main)["listings"][0]["id"], "foncia/2")
            rows.append(result("c"))
            before_main = main.read_bytes()
            self.assertEqual(run("3", failure_casanea=True), 1)
            self.assertEqual(main.read_bytes(), before_main)
            self.assertEqual(scrapper.lire_catalogue(sidecar)["tracking"]["newIds"], ["lacartedescolocs/c"])

    def test_premiere_veille_complete_apres_une_panne_puis_nouveaute_recente(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            directory = Path(tmp)
            catalogue = directory / "catalogue-colocs.js"
            precedent = datetime.now(scrapper.PARIS) - timedelta(days=1)
            connue = result("demo01")
            ancienne = {**result("b"), "published_at": (precedent - timedelta(days=30)).isoformat()}
            scrapper.enregistrer(catalogue, *collect(Session([connue])), precedent)
            copie_partielle = catalogue.read_bytes()
            lignes = [connue, result("a"), ancienne]
            panne = Session(lignes, error=2)
            complet = Session(lignes)
            recent = Session([result("c")])
            options = ["--veille"]

            def passage():
                return actualiser.main(options, loader=lambda _: page(1, 1, 1, "a"), delay=0,
                                       directory=directory, colocs_loader=scrapper.relever)

            with patch.object(scrapper, "Session", side_effect=[panne, complet, recent]):
                self.assertEqual(passage(), 1)
                self.assertEqual(panne.windows, [None, None])
                self.assertEqual(catalogue.read_bytes(), copie_partielle)

                self.assertEqual(passage(), 0)
                self.assertEqual(complet.windows, [None, None])
                stock = scrapper.lire_catalogue(catalogue)
                self.assertTrue(stock["coverage"]["complet"])
                self.assertEqual(stock["firstFullWatchAt"], stock["observedAt"])
                self.assertEqual(stock["tracking"]["newIds"], [])
                self.assertIn("lacartedescolocs/b", {item["id"] for item in stock["listings"]})
                self.assertEqual(stock["tracking"]["firstSeen"]["lacartedescolocs/demo01"], precedent.isoformat())

                self.assertEqual(passage(), 0)
                self.assertTrue(recent.windows and all(jours >= 1 for jours in recent.windows))
                suivant = scrapper.lire_catalogue(catalogue)
                self.assertEqual(suivant["firstFullWatchAt"], stock["firstFullWatchAt"])
                self.assertEqual(suivant["tracking"]["newIds"], ["lacartedescolocs/c"])
                self.assertEqual(len(suivant["listings"]), 4)
                self.assertEqual(suivant["tracking"]["unavailable"], {})

    def test_relecture_complete_hebdomadaire_retire_les_disparues(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()) as erreurs:
            directory = Path(tmp)
            chemin = directory / "catalogue-colocs.js"
            maintenant = datetime.now(scrapper.PARIS)
            a, b, c = result("a"), result("b"), result("c")

            def stock(age_complet, *, date_connue=True):
                complet = maintenant - timedelta(days=age_complet)
                chemin.unlink(missing_ok=True)
                scrapper.enregistrer(chemin, *collect(Session([a, b]), days=None), complet, reference_veille=True)
                scrapper.enregistrer(chemin, *collect(Session([])), maintenant - timedelta(hours=12))
                catalogue = scrapper.lire_catalogue(chemin)
                self.assertEqual(catalogue["lastFullAt"], complet.isoformat())
                if not date_connue:
                    del catalogue["lastFullAt"]
                    chemin.write_text(scrapper.PREFIXE + json.dumps(catalogue) + ";\n", encoding="utf-8")

            def passage(*sessions):
                with patch.object(scrapper, "Session", side_effect=sessions):
                    actualiser.refresh_colocs(directory, scrapper.relever, veille=True)
                catalogue = scrapper.lire_catalogue(chemin)
                return {item["id"].split("/")[1] for item in catalogue["listings"]}, catalogue

            # Moins de sept jours : fenêtre récente, rien n’est retiré.
            stock(6)
            recent = Session([c])
            self.assertEqual(passage(recent)[0], {"a", "b", "c"})
            self.assertTrue(all(jours for jours in recent.windows))

            # Sept jours, y compris pour un catalogue enregistré avant l’ajout de cette date.
            for date_connue in (True, False):
                stock(7, date_connue=date_connue)
                if not date_connue:
                    catalogue = scrapper.lire_catalogue(chemin)
                    self.assertNotIn("lastFullAt", catalogue)
                complet, suivant = Session([a, c]), Session([])
                lues, catalogue = passage(complet)
                self.assertEqual(set(complet.windows), {None})
                self.assertEqual(lues, {"a", "c"})
                self.assertEqual(catalogue["tracking"]["unavailable"], {"lacartedescolocs/b": "absent"})
                self.assertEqual(catalogue["tracking"]["newIds"], ["lacartedescolocs/c"])
                self.assertEqual(catalogue["lastFullAt"], catalogue["observedAt"])
                passage(suivant)
                self.assertTrue(all(jours for jours in suivant.windows))

            # Une relecture en échec garde les annonces, lit la fenêtre récente et reste à refaire.
            stock(8)
            lues, catalogue = passage(Session([a, c], error="c"), Session([c]))
            self.assertEqual(lues, {"a", "b", "c"})
            self.assertIn("reprendre au prochain passage", erreurs.getvalue())
            self.assertEqual(passage(Session([a, c]))[0], {"a", "c"})

    def test_une_coupure_pendant_la_lecture_est_retentee(self):
        def session(*lectures):
            session = scrapper.Session(delai=0)
            session.opener = MagicMock()
            reponse = session.opener.open.return_value.__enter__.return_value
            reponse.status = 200
            reponse.read.side_effect = lectures
            return session

        coupures = (TimeoutError("The read operation timed out"), ConnectionResetError("coupée"), IncompleteRead(b""))
        with patch.object(scrapper.time, "sleep"):
            for coupure in coupures:
                with self.subTest(coupure=coupure):
                    self.assertEqual(session(coupure, coupure, b"page")._lire("https://example.test/"), (200, "page"))
                    # Une coupure qui dure devient une erreur du collecteur, qui laisse passer le relevé du jour.
                    with self.assertRaises(scrapper.Erreur):
                        session(coupure, coupure, coupure)._lire("https://example.test/")

    def test_regle_de_prix_appliquee_au_catalogue_existant(self):
        nuit = {**result("nuit"), "cost_total_rent": 60, "description": "60 euros la nuit."}
        mois = {**result("mois"), "cost_total_rent": 600, "description": "600 € par mois. Caution 600 €."}
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()) as erreurs:
            directory = Path(tmp)
            chemin = directory / "catalogue-colocs.js"
            ancien = scrapper.fusionner(None, *collect(Session([nuit, mois])), datetime.now(scrapper.PARIS) - timedelta(days=1))
            # Catalogue enregistré avant la lecture de la périodicité.
            del ancien["readingVersion"]
            for item in ancien["listings"]:
                if item["id"].endswith("/nuit"):
                    del item["quotedPrice"], item["pricePeriod"], item["priceNote"]
                    item["price"] = 60
            chemin.write_text(scrapper.PREFIXE + json.dumps(ancien) + ";\n", encoding="utf-8")
            panne, recent = Session([nuit, mois], error="mois"), Session([])
            complet, suivant = Session([nuit, mois]), Session([])
            with patch.object(scrapper, "Session", side_effect=[panne, recent, complet, suivant]):
                # Une relecture en échec laisse passer le relevé du jour et sera reprise.
                actualiser.refresh_colocs(directory, scrapper.relever)
                self.assertIn("fiche(s) illisible(s)", erreurs.getvalue())
                self.assertTrue(all(jours >= 1 for jours in recent.windows))
                self.assertNotIn("readingVersion", scrapper.lire_catalogue(chemin))
                actualiser.refresh_colocs(directory, scrapper.relever)
                self.assertEqual(complet.windows, [None])
                catalogue = scrapper.lire_catalogue(chemin)
                prix = {item["id"].split("/")[1]: (item["price"], item.get("quotedPrice"), item.get("pricePeriod"))
                        for item in catalogue["listings"]}
                self.assertEqual(prix, {"nuit": (None, 60, "la nuit"), "mois": (600, None, None)})
                self.assertEqual(catalogue["tracking"]["firstSeen"], ancien["tracking"]["firstSeen"])
                self.assertEqual(catalogue["tracking"]["newIds"], [])
                actualiser.refresh_colocs(directory, scrapper.relever)
                self.assertTrue(all(jours >= 1 for jours in suivant.windows))
                self.assertEqual(len(scrapper.lire_catalogue(chemin)["listings"]), 2)

    def test_chambre_barbes_relevee_a_la_nuit(self):
        # Fiche 9y3qzr telle que publiée le 11 décembre 2026 : « 60 €/mois » dans l’en-tête du site.
        raw = {**result("9y3qzr", "sous-locations", kind="sublet"), "main_title": "Appartement 4 pièces de 80 m²",
               "address_street": "Boulevard Barbès", "address_postal_code": "75018",
               "cost_total_rent": 60, "cost_rent": 60, "cost_charges": 0, "cost_caution": 500,
               "room_surface": 30, "lodging_surface": 80,
               "rooms": [{"index": 1, "cost_total_rent": 60, "cost_rent": 60, "cost_charges": 0, "surface": 30,
                          "is_available": True, "availability": "2026-10-22"}],
               "description": "PARIS 18 - Sous loc<br><br>Je sous-loue une chambre de 30m2 dans un grand appartement "
                              "de 80m2 sur plusieurs périodes.<br>&gt;Du 15 au 19 décembre<br>&gt;Du 24 au 28 décembre"
                              "<br>&gt;Du 15 février au 2 mars<br><br>60 euros la nuit, régressif si période longue."}
        item = scrapper.fiche_vers_liste(raw, None)
        self.assertEqual((item["type"], item["price"], item["quotedPrice"], item["pricePeriod"], item["privateArea"]),
                         ("colocation", None, 60, "la nuit", 30))
        # La même sous-location au mois garde son loyer, malgré la caution et les frais ponctuels.
        raw["description"] = "Sous-location, loyer 60 € par mois. Caution : 500 €. Frais de ménage : 60 € pour le séjour."
        item = scrapper.fiche_vers_liste(raw, None)
        self.assertEqual(item["price"], 60)
        self.assertNotIn("priceNote", item)



if __name__ == "__main__":
    unittest.main()
