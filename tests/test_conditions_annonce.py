import unittest

import conditions_annonce
from conditions_annonce import application_access, lease_condition


class CandidaturePayante(unittest.TestCase):
    def access(self, body):
        result = application_access("Appartement à louer, Paris 5ème (75)", body)
        return result and result["access"]

    def test_phrase_signalee(self):
        body = ("Logement de démonstration. "
                "L’accès aux candidatures nécessite un abonnement TestImmo.")
        self.assertEqual(application_access("T1", body), {
            "access": "required", "quote": "L'accès aux candidatures nécessite un abonnement TestImmo."})

    def test_autres_formulations_relevees(self):
        for body in (
            "Exemple fictif. La candidature pour ce logement se fait via l'espace candidat dédié, accessible par abonnement.",
            "L'accès au dépôt de dossier locataire nécessite un abonnement mensuel.",
            "L'accès au dépôt de dossier et à la mise en relation avec les propriétaires via la plateforme AlloAppart "
            "nécessite un abonnement mensuel de 12.34 € sans engagement. Séjour clair.",
        ):
            self.assertEqual(self.access(body), "required", body)
        self.assertTrue(application_access("", body)["quote"].endswith("12.34 € sans engagement."))

    def test_rien_sans_abonnement_necessaire(self):
        for body in (
            "Les candidatures et le suivi des dossiers sont centralisés sur Loximo.",
            "Pour candidater, créez un compte gratuit sur Loximo.",
            "L'accès aux candidatures nécessite un abonnement gratuit.",
            "L'accès aux candidatures ne nécessite aucun abonnement.",
            "L'accès aux candidatures ne nécessite pas un abonnement.",
            "La candidature se fait en ligne, sans abonnement.",
            "Un service d'accompagnement optionnel et payant à la constitution du dossier locataire peut être proposé.",
            "Le locataire devra souscrire son propre abonnement auprès de l'opérateur de son choix.",
            "Dépenses d'énergie entre 820 € et 1150 € (abonnements compris). Dossier de candidature par courriel.",
            "L'accès à la fibre nécessite un abonnement internet. Pour candidater, écrivez-moi.",
            "Pour candidater, merci d'appeler Allo Pierre à l'appartement témoin.",
        ):
            self.assertIsNone(self.access(body), body)

    def test_service_payant_sans_obligation_ecrite(self):
        for body in (
            "Vous réglez 29,00 €/mois uniquement pendant la durée de votre recherche. Sans engagement.",
            "Combien ça coûte ? 34 € par mois (29 € pour les étudiants), uniquement pendant votre recherche.",
            "Pour seulement 24,90 €/mois, sans engagement et sans frais d'agence, simplifiez votre recherche de logement : un seul dossier.",
            "L'utilisation du service repose sur un abonnement de 24,90 € par mois, sans engagement.",
            "L'accès aux candidatures nécessite un abonnement TestImmo. Cet abonnement est facultatif.",
            "Pour candidater, merci de passer par AlloAppart.",
            "Dossier à déposer sur Allo Appart.",
        ):
            self.assertEqual(self.access(body), "paid", body)
        self.assertEqual(application_access("T2", "Séjour clair. Candidatures via AlloAppart. Cave.")["quote"],
                         "Candidatures via AlloAppart.")

    def test_champ_absent_par_defaut(self):
        item = {}
        conditions_annonce.note_conditions(item, "Studio", "Contactez-moi.")
        self.assertEqual(item, {})


class Bail(unittest.TestCase):
    def kind(self, body):
        result = lease_condition("Appartement à louer, Paris 5ème (75)", body)
        return result and result["kind"]

    def test_phrases_explicites(self):
        for body, kind in (
            ("Bail code civil résidence secondaire uniquement.", "secondary"),
            ("LOCATION EXCLUSIVEMENT EN RÉSIDENCE SECONDAIRE (DPE : G)", "secondary"),
            ("Bail code civil uniquement (bail au nom d’une société).", "company"),
            ("Exemple meublé uniquement en bail Code Civil (résidence secondaire ou en "
             "bail société) Honoraires à préciser.", "secondary_or_company"),
            ("Disponible UNIQUEMENT avec un BAIL CODE CIVIL (LOUER VIA UNE SOCIÉTÉ) OU POUR RÉSIDENCE SECONDAIRE.", "secondary_or_company"),
            ("Bail de droit civil, logement non destiné à la résidence principale du locataire.", "secondary_or_company"),
            ("Ce logement est disponible pour un bail mobilité UNIQUEMENT.", "mobility"),
            ("Bail société ou bail mobilité uniquement en résidence secondaire.", "mobility_or_not_main"),
            ("Bail longue durée (résidence principale) ou en bail CODE CIVIL "
             "(résidence secondaire ou bail société)", "main_or_other"),
            ("Bail loi 89 en résidence principale.", "main"),
        ):
            self.assertEqual(self.kind(body), kind, body)

    def test_mentions_a_confirmer(self):
        for body in (
            "Bail soumis au Code civil.",
            "BAIL CODE CIVIL UNIQUEMENT",
            "Bail code civil (résidence secondaire)",
            "Honoraires bail résidence secondaire/bail société/bail mobilité : 10% HT du loyer annuel HC.",
            "En cas de bail code civil (bail au nom d'une société, résidence secondaire), honoraires à la charge du locataire.",
            "CONTACT UNIQUEMENT PAR MAIL BAIL CODE CIVIL (résidence secondaire ou bail société)",
            "Bail code civil (résidence secondaire ou société) à seulement 5 min du métro",
            "Eligible au bail mobilité",
            "Bail loi 89 en résidence principale. Bail société uniquement.",
        ):
            self.assertEqual(self.kind(body), "unsure", body)

    def test_rien_sur_le_bail(self):
        for body in (
            "Idéal pied-à-terre.",
            "La société de gestion organise les visites uniquement le samedi.",
            "Il ne s'agit pas d'une résidence secondaire.",
            "Studio meublé, disponible de suite.",
        ):
            self.assertIsNone(self.kind(body), body)

    def test_phrase_courte_conservee(self):
        quote = lease_condition("T2", "x" * 400 + " bail société uniquement " + "y" * 400)["quote"]
        self.assertIn("bail société uniquement", quote)
        self.assertLess(len(quote), 260)


if __name__ == "__main__":
    unittest.main()
