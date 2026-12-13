import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dates_diffusion import first_publications


class PremiereDiffusion(unittest.TestCase):
    def test_une_remontee_garde_la_premiere_date(self):
        avant = {"listings": [{"id": "a", "published": "2026-01-05"}], "tracking": {}}
        dates = first_publications([{"id": "a", "published": "2026-12-10"}], avant)
        self.assertEqual(dates, {"a": "2026-01-05"})

    def test_le_retour_apres_une_absence_garde_l_historique(self):
        absente = {"listings": [], "tracking": {"firstPublished": {"a": "2026-01-05"}}}
        self.assertEqual(first_publications([], absente), {"a": "2026-01-05"})
        self.assertEqual(first_publications([{"id": "a", "published": "2026-12-10"}], absente), {"a": "2026-01-05"})

    def test_la_creation_precede_la_date_affichee(self):
        fiche = {"id": "c", "published": "2026-12-10", "createdAt": "2026-02-12T16:17:02.769+01:00"}
        self.assertEqual(first_publications([fiche, {"id": "sans date", "published": None}], None), {"c": "2026-02-12"})


if __name__ == "__main__":
    unittest.main()
