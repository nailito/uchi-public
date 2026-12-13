import unittest

import voies_paris


INDEX = {"streets": [
    ["Rue Ganneron", "75018", 48887000, 2328000, [1, 0, 0, 99, 9000, 0]],
    ["Rue de l’Évangile", "75018", 48895000, 2360000, []],
    ["Rue Unique", "75015", 48840000, 2300000, [3, 0, 0]],
]}


class VoiesParisTest(unittest.TestCase):
    def test_cle_voie_conserve_le_nom_ban(self):
        self.assertEqual(voies_paris.cle_voie_ban("75018", "Rue de l’Évangile"), "75018|Rue de l’Évangile")

    def test_echantillon_garde_les_extremites_et_un_point_tous_les_75_m(self):
        ligne = ["Rue Test", "75018", 48887000, 2328000, [n for i in range(101) for n in (i, i * 90, 0)]]
        pts = voies_paris.echantillon(voies_paris.points_voie(ligne))
        self.assertIn((48.887, 2.328), pts)
        self.assertIn((48.896, 2.328), pts)
        self.assertTrue(13 <= len(pts) <= 16, len(pts))
        self.assertTrue(all(voies_paris.distance_m(a, b) >= 75 for i, a in enumerate(pts) for b in pts[i + 1:]))

    def test_echantillon_un_point_ou_aucun(self):
        self.assertEqual(voies_paris.echantillon([]), [])
        self.assertEqual(voies_paris.echantillon([(48.84, 2.3)]), [(48.84, 2.3)])
        self.assertEqual(voies_paris.points_voie(INDEX["streets"][1]), [(48.895, 2.36)])

    def test_voies_a_calculer_par_champ_ou_par_repere(self):
        fiches = [
            {"id": "a", "exact": False, "locationPrecision": "street", "street": "75018|Rue Ganneron",
             "lat": 0, "lon": 0, "postalCode": "75018"},
            {"id": "b", "exact": False, "locationPrecision": "street", "lat": 48.84, "lon": 2.3, "postalCode": "75015"},
            {"id": "c", "exact": True, "locationPrecision": "address", "lat": 48.84, "lon": 2.3, "postalCode": "75015"},
            {"id": "d", "exact": False, "locationPrecision": "approximate", "lat": 48.84, "lon": 2.3,
             "postalCode": "75015"},
            {"id": "e", "exact": False, "locationPrecision": "street", "street": "75018|Rue Disparue",
             "lat": 1, "lon": 1, "postalCode": "75018"},
        ]
        voies, par_fiche = voies_paris.voies_a_calculer(fiches, INDEX)
        self.assertEqual(par_fiche, {"a": "75018|Rue Ganneron", "b": "75015|Rue Unique"})
        self.assertEqual(set(voies), {"75018|Rue Ganneron", "75015|Rue Unique"})

    def test_points_sans_trajet_ecartes_de_la_voie(self):
        voies = {"75017|Boulevard de Dixmude": ["a", "b", "c"], "75020|Rue Isolée": ["d"]}
        trajets = {"a": [(640.0, 0)], "b": [], "c": [(720.0, 1)]}
        self.assertEqual(voies_paris.points_avec_trajet(voies, trajets),
                         {"75017|Boulevard de Dixmude": ["a", "c"], "75020|Rue Isolée": []})

INDEX_CITEES = {"streets": [
    ["Boulevard Voltaire", "75011", 48858000, 2378000, []],
    ["Rue Oberkampf", "75011", 48865000, 2375000, []],
    ["Rue de la Villa Test", "75011", 48860000, 2380000, []],
    ["Villa Test", "75011", 48861000, 2381000, []],
    ["Jardin Test", "75011", 48862000, 2382000, []],
    ["Rue de Rivoli", "75004", 48856000, 2356000, []],
]}


class VoiesCiteesTest(unittest.TestCase):
    def setUp(self):
        self.repertoire = voies_paris.repertoire_voies(INDEX_CITEES)

    def noms(self, texte, code_postal="75011"):
        return [ligne[0] for ligne in voies_paris.voies_citees(texte, code_postal, self.repertoire)]

    def test_texte_normalise_developpe_les_abreviations_de_voies(self):
        self.assertEqual(voies_paris.texte_normalise("12 Bd. Voltaire, à l’angle de l’Av. Parmentier"),
                         " 12 boulevard voltaire a l angle de l avenue parmentier ")

    def test_voies_du_code_postal_dans_l_ordre_du_texte(self):
        self.assertEqual(self.noms("Studio à l'angle rue Oberkampf / bd Voltaire, proche de la rue de Rivoli."),
                         ["Rue Oberkampf", "Boulevard Voltaire"])

    def test_voie_la_plus_longue_et_types_de_voie_seulement(self):
        texte = "Au 3 rue de la Villa Test, face au Jardin Test."
        self.assertEqual(self.noms(texte), ["Rue de la Villa Test"])
        self.assertEqual(self.noms(texte, "75020"), [])
        self.assertEqual(self.noms("Rien à signaler."), [])


if __name__ == "__main__":
    unittest.main()
