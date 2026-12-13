import unittest

from actualiser import listing
from extraction_logement import extract_listing_details, set_aside_unconfirmed_rent


class ExtractionLogementTest(unittest.TestCase):
    def verify(self, title, body, price, area, expected):
        result = extract_listing_details(title, body, price, area)
        self.assertEqual({key: result[key] for key in expected}, expected)

    def test_studio_loyer_hors_charges_et_provision_lies(self):
        self.verify("Studio meublé", "Loyer : 850 € hors charges + 80 € de charges.", 850, 20, {
            "priceScope": "whole", "chargeStatus": "HC",
            "rentExcludingCharges": 850, "monthlyCharges": 80, "rentIncludingCharges": 930,
            "totalArea": 20, "privateArea": None,
        })

    def test_chambre_en_colocation_surfaces_distinctes(self):
        self.verify("Chambre à louer en colocation", "Chambre de 12 m² dans un appartement de 80 m². 780 € CC.", 780, 80, {
            "type": "colocation", "priceScope": "room", "chargeStatus": "CC", "rentIncludingCharges": 780,
            "privateArea": 12, "totalArea": 80,
        })

    def test_loyer_global_dans_offre_de_chambre(self):
        self.verify("Chambre en colocation", "Loyer du logement entier : 2 400 € CC. Trois chambres.", 2400, 80, {
            "type": "colocation", "priceScope": "whole", "rentIncludingCharges": 2400, "privateArea": None,
        })

    def test_deux_perimetres_pas_de_melange(self):
        self.verify("Chambre en colocation", "Loyer de la chambre : 750 € HC. Charges globales : 250 € par mois. Loyer global : 2 500 € CC.", 750, 80, {
            "type": "colocation", "priceScope": "room", "chargeStatus": "HC",
            "rentExcludingCharges": 750, "rentIncludingCharges": None, "monthlyCharges": None,
        })

    def test_chambre_chez_habitant(self):
        self.verify("Chambre chez l’habitant de 14 m²", "Loyer mensuel charges incluses : 690 €.", 690, 14, {
            "type": "chez_habitant", "priceScope": "room", "rentIncludingCharges": 690, "privateArea": 14,
        })

    def test_chambre_disponible_dans_appartement_partage(self):
        self.verify("Appartement à louer, Paris 15ème", "Appartement de 90m² comprenant 4 chambres privatives. Votre chambre privative de 12,19m². Les espaces partagés avec vos colocataires seront la cuisine et le salon.", 1150, 12, {
            "type": "colocation", "priceScope": "room", "privateArea": 12.19, "totalArea": 90,
        })

    def test_logement_entier_ouvert_aux_colocataires(self):
        for mentions in ("Colocation pour deux possible.", "Colocataires acceptés sur dossier.", "Colocation acceptée."):
            with self.subTest(mentions=mentions):
                self.verify("Appartement 4 pièces", mentions, 2560, 70, {
                    "type": "entier_colocation", "priceScope": "whole", "totalArea": 70, "privateArea": None,
                })

    def test_refus_de_colocation(self):
        self.verify("Appartement 4 pièces, idéal en colocation", "Colocation non acceptée.", 2560, 70, {"type": "entier"})

    def test_offre_mixte_sans_perimetre_de_prix(self):
        self.verify("Beau 3P meublé 64 m²", "Chambre en colocation ou location complète. Superficie totale : 64 m². 2 300 € CC.", 2300, 64, {
            "type": "indetermine", "priceScope": "unknown", "chargeStatus": "CC", "rentIncludingCharges": None,
            "privateArea": None, "totalArea": 64,
        })

    def test_provisions_mensuelles_et_base_raccordees_au_prix_publie(self):
        body = ("Loyer de référence majoré (loyer de base à ne pas dépasser) 1 648 €/mois. "
                "Loyer de base 1 500 €/mois. Provision sur charges 150 €/mois, régularisation annuelle. "
                "Dépôt de garantie 1 500 €.")
        self.verify("Appartement à louer", body, 1650, 36, {
            "chargeStatus": "CC", "rentExcludingCharges": 1500, "monthlyCharges": 150, "rentIncludingCharges": 1650,
        })
        self.verify("Appartement à louer", body, 1700, 36, {
            "chargeStatus": None, "rentExcludingCharges": None, "monthlyCharges": 150, "rentIncludingCharges": None,
        })

    def test_provision_ecrite_verifiee_par_les_deux_loyers(self):
        self.verify("Appartement à louer", "Loyer mensuel hors charges : 1 728 €. * Provisions sur charges : 85 €. * Loyer mensuel charges comprises : 1 813 €.", 1813, 40, {
            "chargeStatus": "CC", "rentExcludingCharges": 1728, "monthlyCharges": 85, "rentIncludingCharges": 1813,
        })

    def test_frais_et_garanties_exclus(self):
        cases = (
            "Loyer : 650 €/mois CC. Garantit demandé 2 mois de loyer HC : 1 150 €.",
            "Loyer : 650 €/mois CC. Loyer hors charges : 1 150 €.",
            "Loyer : 650 €/mois CC. Dépôt de garantie : 650 € HC. Honoraires : 650 € HC.",
        )
        for body in cases:
            with self.subTest(body=body):
                self.verify("Chambre meublée", body, 650, 10, {
                    "chargeStatus": "CC", "rentIncludingCharges": 650, "rentExcludingCharges": None, "monthlyCharges": None,
                })

    def test_tarifs_non_mensuels_exclus(self):
        for body in ("Loyer : 700 € CC / semaine.", "Loyer : 700 € CC par nuit.", "Loyer HC : 700 €/an.",
                     "Entre 500 € et 700 € CC.", "À partir de 700 € CC."):
            with self.subTest(body=body):
                self.verify("Studio", body, 700, 20, {"chargeStatus": None, "rentIncludingCharges": None})

    def test_arrondi_du_flux_et_charges_liees(self):
        self.verify("Appartement T3", "Loyer de 2 025,62 € par mois charges comprises dont 140,00 € par mois de provision pour charges.", 2026, 76, {
            "chargeStatus": "CC", "rentExcludingCharges": 1885.62, "monthlyCharges": 140, "rentIncludingCharges": 2025.62,
        })

    def test_annonce_sans_ventilation_conserve_les_valeurs_publiees(self):
        result = listing({"provider": "paruvendu", "provider_offer_id": 99, "subject": "Chambre meublée", "price": 780, "square": 80}, {})
        self.assertEqual(result["price"], 780)
        self.assertEqual(result["area"], 80)
        self.assertIsNone(result["privateArea"])
        self.assertIsNone(result["totalArea"])
        self.assertIsNone(result["rentIncludingCharges"])

    def rent_after(self, price, body, title="Chambre", **fields):
        item = {"price": price, "chargeStatus": None, "rentIncludingCharges": None,
                "rentExcludingCharges": None, "monthlyCharges": None, **fields}
        set_aside_unconfirmed_rent(item, title, body)
        return item

    def test_tarif_non_mensuel_du_descriptif(self):
        for price, body, period in (
            (43, "Du 6 au 9 avril. 43 euros la nuit. €43 per night.", "la nuit"),
            (83, "Studio à la nuit 83e. Tarif dégressif à 77e la nuit.", "la nuit"),
            (671, "375 euros la semaine, 671 euros la quinzaine", "la quinzaine"),
            (290, "Du 1 au 8 avril. 290€ pour la période.", "pour la période"),
            (361, "Du 11 au 24 avril 361€ sur la période", "pour la période"),
            (735, "735e pour deux semaines.", "pour deux semaines"),
            (310, "Loyer de 310e tout compris pour 5 jours. Caution de 130€", "pour 5 jours"),
        ):
            with self.subTest(body=body):
                item = self.rent_after(price, body, chargeStatus="CC", rentIncludingCharges=price)
                self.assertEqual((item["quotedPrice"], item["pricePeriod"]), (price, period))
                for field in ("price", "chargeStatus", "rentIncludingCharges", "rentExcludingCharges", "monthlyCharges"):
                    self.assertIsNone(item[field])
                self.assertTrue(item["priceNote"])

    def test_tarif_a_la_nuit_charges_ajoutees_par_le_site(self):
        item = self.rent_after(70, "60 € la nuit", rentIncludingCharges=70, rentExcludingCharges=60, monthlyCharges=10)
        self.assertEqual((item["price"], item["quotedPrice"], item["pricePeriod"]), (None, 60, "la nuit"))

    def test_loyer_mensuel_conserve(self):
        for price, body in (
            (1000, "Deposit of 300€ for the stay. 1000€ / month, 310€/week for short visits. "
                   "Alternative rate 320€/week"),
            (700, "700 € / mois 200 € / semaine 40 € / jour"),
            (950, "950 € PAR MOIS. Équivalent annoncé de 79 € la nuit."),
            (951, "URGENT 901 euros for one month // 350 euros for 1 week"),
            (550, "La chambre est proposée à 600€/mois ou 25€/nuitée, compris électricité."),
            (720, "La caution est 2 mois de loyer soit 1440€. Loyer 720€/mois tout inclus."),
            (600, "Sous-location. Caution : 600 € pour la période. Frais de ménage : 40 € pour le séjour."),
            (600, "Ménage et changement des draps une fois par semaine : 60€ par semaine."),
            (1455, "Petits-déjeuners livrés (thé, café, crêpes et/ou viennoiseries) : 30€ par semaine."),
            (390, "Sous-location pour une durée courte, de 1 semaine à 3 mois. Pour la nuit : coin chambre séparé."),
            (180, "Petite chambre en sous-location."),
            (800, "Loyer mensuel : 800 €. Trajet au 5e étage, 13e arrondissement la semaine."),
            (990, "Loyer 900 € et 90 € de charges, soit 990 € par mois. Dépannage possible : 70 € la nuit."),
            (None, "60 € la nuit"),
        ):
            with self.subTest(body=body):
                item = self.rent_after(price, body)
                self.assertEqual(item["price"], price)
                self.assertNotIn("quotedPrice", item)

    def test_sous_location_de_moins_d_un_mois_sans_tarif_ecrit(self):
        for body in (
            "Je sous-loue ma chambre du 20 avril au 5 mai.",
            "Je souhaite sous-louer ma chambre pour la période du 17 avril au 10 mai.",
            "**Sous-location chambre meublée – du 8 avril au 1er mai 2027**",
            "Je sous-loue ma chambre du 4 au 22 février.",
        ):
            with self.subTest(body=body):
                item = self.rent_after(300, body)
                self.assertEqual((item["price"], item["quotedPrice"]), (None, 300))
                self.assertNotIn("pricePeriod", item)
                self.assertIn("moins d’un mois", item["priceNote"])
        for body in (
            "Je sous-loue ma chambre du 17 décembre au 11 janvier. Le loyer est de 300€/mois.",
            "Je sous-loue ma chambre du 22 décembre au 30 janvier.",
            "Je sous-loue ma chambre du 1er au 28 février.",
            "Sous-location du 4 au 19 décembre ou du 10 janvier au 15 mars.",
            "Chambre en colocation. Visites du 23 au 27 novembre.",
            "Je sous-loue ma chambre à partir du 17 décembre.",
            "Je sous-loue ma chambre du 31 février au 2 mars.",
        ):
            with self.subTest(body=body):
                self.assertEqual(self.rent_after(300, body)["price"], 300)

    def test_periodicite_ambigue_a_verifier(self):
        for price, body in (
            (700, "Pas de location longue durée. Hébergement ponctuel. 70€ nuit. Tarifs préférentiels. Wifi 10 € par mois."),
            (1070, "Le loyer pour la période est de 1100€ (charges comprises) et une caution de 500€."),
            (600, "600 € par mois. 600 € pour la période."),
        ):
            with self.subTest(body=body):
                item = self.rent_after(price, body)
                self.assertEqual((item["price"], item["quotedPrice"]), (None, price))
                self.assertNotIn("pricePeriod", item)
                self.assertIn("vérifier", item["priceNote"])
        self.assertEqual(self.rent_after(1070, "Le loyer pour la période est de 1100€")["priceNote"],
                         "Périodicité à vérifier : l’annonce indique 1\u202f100 € pour la période.")


if __name__ == "__main__":
    unittest.main()
