import unittest

from conditions_annonce import note_conditions
from details_annonce import read_details


class DetailsTest(unittest.TestCase):
    def check(self, field, cases, title="Studio", published="2026-12-10"):
        for text, expected in cases:
            with self.subTest(text=text):
                found = read_details(title, text, published).get(field)
                if expected is None:
                    self.assertIsNone(found)
                else:
                    self.assertEqual(found["value"], expected[0] if isinstance(expected, tuple) else expected)
                    self.assertTrue(found["quote"])

    def test_floor(self):
        self.check("floor", [
            ("Appartement situé au 3ème étage sans ascenseur.", 3),
            ("Au 6e et dernier étage d'un bel immeuble.", 6),
            ("Au premier étage sur cour.", 1),
            ("Studio en rez-de-chaussée sur cour.", 0),
            ("Situé au RDC, au calme.", 0),
            ("Au 2ème étage, commerces en rez-de-chaussée.", 2),
            ("Immeuble de 6 étages avec gardien.", None),
            ("Local vélo au rez-de-chaussée.", None),
            ("Au dernier étage.", None),
            ("Studio au 5ᵉ étage.", 5),
            ("Copropriété avec rez de jardin partagé.", None),
            ("Chambre au 2ème étage, salon au 1er étage.", None),
            ("Dans une résidence, laverie au rez-de-chaussée.", None),
        ])

    def test_elevator(self):
        self.check("elevator", [
            ("3ème étage avec ascenseur.", True),
            ("5ème étage sans ascenseur.", (False,)),
            ("Il n'y a pas d'ascenseur.", (False,)),
            ("Ascenseur : non", (False,)),
            ("Proche métro.", None),
        ])

    def test_shared_toilet(self):
        self.check("sharedToilet", [
            ("WC sur le palier.", True),
            ("Toilettes communes sur palier, douche privative.", True),
            ("W.C. à l'étage partagés avec deux voisins.", True),
            ("Salle d'eau avec WC.", (False,)),
            ("WC séparés.", (False,)),
            ("Pas de toilettes sur le palier.", (False,)),
            ("Colocation, WC partagés.", None),
            ("Deux appartements sur le palier.", None),
            ("Les toilettes, situées sur le palier, sont privatives.", True),
            ("Deux WC communs sur le palier.", True),
            ("Salle de bains avec WC et un débarras sur le palier.", (False,)),
            ("Salle d'eau WC + une annexe située sur le palier.", None),
            ("Salle d'eau avec WC. Autre WC sur le palier.", (None,)),
        ])

    def test_availability(self):
        self.check("availableFrom", [
            ("Disponible immédiatement.", "immediate"),
            ("Libre de suite.", "immediate"),
            ("DISPONIBLE MAINTENANT", "immediate"),
            ("Disponible à partir du 5 janvier 2027.", "2027-01-05"),
            ("Disponible le 05/01/2027", "2027-01-05"),
            ("Libre au 1er février.", "2027-02-01"),
            ("Disponible début janvier.", "2027-01"),
            ("Disponible le 31 février 2027.", None),
            ("Je suis disponible pour toute question.", None),
            ("Visites disponibles.", None),
        ])
        # Sans année, la date suit la publication, pas le jour de la lecture.
        self.check("availableFrom", [("Disponible le 5 janvier.", "2026-01-05")], published="2025-12-20")

    def test_energy(self):
        self.check("energy", [
            ("DPE : D - GES : B", "D"),
            ("Classe énergie : E", "E"),
            ("Diagnostic de performance énergétique (DPE) : C", "C"),
            ("DPE : A venir", None),
            ("DPE en cours.", None),
            ("dpe d'avant juillet 2021", None),
        ])

    def test_guarantees(self):
        self.check("visale", [
            ("Garantie Visale acceptée.", True),
            ("Nous acceptons les dossiers Visale.", True),
            ("Visale non acceptée.", (False,)),
            ("Pas de Visale.", (False,)),
            ("Garantie Visale.", (None,)),
            ("Pas d'APL ni de Visale.", (False,)),
        ])
        self.check("guarantor", [
            ("Garant exigé.", "required"),
            ("Aucun garant demandé.", "not_required"),
            ("Pas de garant nécessaire.", "not_required"),
            ("Pas besoin de garant, on me le demande souvent.", "not_required"),
            ("Aucun garant accepté.", "not_accepted"),
            ("Pas de garants ni de caution bancaire possibles.", "not_accepted"),
            ("Aucun garant ne pourra être accepté.", "not_accepted"),
            ("Trois fois le loyer, sans garant (garant accepté pour les étudiants).", (None,)),
            ("Dépôt de garantie : 900 €", None),
        ])
        self.check("fixedTerm", [
            ("CDD accepté.", True),
            ("CDI exigé, trois fois le loyer.", (False,)),
            ("CDI uniquement.", (False,)),
            ("Vous êtes en CDI ou en CDD.", None),
        ])

    def test_amounts(self):
        self.check("agencyFees", [
            ("Honoraires à la charge du locataire : 345,50 € TTC dont 60 € d'état des lieux.", 345.5),
            ("Honoraires de 12 €/m² maximum.", None),
            ("Complément de loyer : Aucun Honoraires locataire : 15,13 € TTC / m²", None),
            ("Honoraires de location 12 % du loyer annuel 2.000 €/mois", None),
            ("Honoraires locataire 15 € TTC / m².", None),
            ("Sans frais d'agence.", (0,)),
            ("Trouvez votre recherche de logement, entre particuliers et sans frais d'agence.", None),
            ("Les locations sont certifiées sans frais d'agence. Comment ça marche ?", None),
        ])
        self.check("deposit", [
            ("Dépôt de garantie : 1 850 €", 1850),
            ("Dépôt de garantie : 1.850,50 €", 1850.5),
            ("Dépôt de garantie d'un mois.", None),
            ("Dépôt de garantie 3 €.", None),
            ("Dépôt de garantie : 0 €.", (0,)),
        ])

    def test_quotes_never_carry_contacts(self):
        details = read_details("", "WC sur le palier, appelez le 06 12 34 56 78 ou ecrivez@exemple.fr vite.", None)
        quote = details["sharedToilet"]["quote"]
        self.assertNotIn("06 12", quote)
        self.assertNotIn("@", quote)

    def test_disguised_phone_numbers_are_removed_but_dates_stay(self):
        quote = read_details("", "SMS au 06.12.34 /56 78 2e étage", None)["floor"]["quote"]
        self.assertNotIn("56", quote)
        for number in ("(33)612345678", "(+33) 6 12 34 56 78", "0033612345678", "zero612345678", "Zéro 6 12 34 56 78"):
            quote = read_details("", f"2e étage {number}", None)["floor"]["quote"]
            self.assertEqual(quote, "2e étage [coordonnée retirée]")
        self.assertIn("05/01/2027", read_details("", "Disponible le 05/01/2027 1200 €", None)["availableFrom"]["quote"])

    def test_silence_adds_nothing(self):
        self.assertEqual(read_details("Studio", "Beau studio lumineux.", "2026-12-10"), {})
        item = {"published": "2026-12-10"}
        note_conditions(item, "Studio", "Beau studio lumineux.")
        self.assertEqual(item, {"published": "2026-12-10"})

    def test_every_source_gets_details_with_its_conditions(self):
        item = {"published": "2026-12-10"}
        note_conditions(item, "Studio", "Au 4e étage.")
        self.assertEqual(item["details"]["floor"]["value"], 4)


if __name__ == "__main__":
    unittest.main()
