import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build_demo


class DemoTest(unittest.TestCase):
    def test_build_ignores_local_data_and_unlisted_assets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            build_demo.copy_ui(root)
            for name in ("public-files.txt", "examples/routes.js"):
                dest = root / name
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes((build_demo.ROOT / name).read_bytes())
            for name in ("catalogue.js", "catalogue-colocs.js", "assets/marche-metro.js",
                         "assets/extra.js", "uchi-selection.json", ".env"):
                (root / name).write_text("PRIVATE_SENTINEL")
            target = root / "site"
            with patch.object(build_demo, "ROOT", root):
                build_demo.build(target)
            for f in target.rglob("*"):
                if f.is_file():
                    self.assertNotIn(b"PRIVATE_SENTINEL", f.read_bytes(), str(f))
            for asset in re.findall(r'(?:src|href)="([^":#]+\.(?:js|css))"', (target / "index.html").read_text()):
                self.assertTrue((target / asset).is_file(), asset)
            for f in ("catalogue.js", "catalogue-colocs.js"):
                catalog = json.loads((target / f).read_text().split(" = ", 1)[1].strip().rstrip(";"))
                self.assertTrue(catalog["demo"])
                self.assertEqual(len(catalog["listings"]), 4)
                self.assertTrue(all(x["id"].startswith("demo/") and not x["url"] for x in catalog["listings"]))
