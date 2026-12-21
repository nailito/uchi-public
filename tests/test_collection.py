import base64
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import collection


class CollectionTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / "assets").mkdir()
        for name, variable in collection.FILES.items():
            obj = {"listings": [{"id": "test"}], "observedAt": "2026-01-01", "routes": {"point": []}}
            (self.root / name).write_text("window." + variable + " = " + json.dumps(obj) + ";")

    def test_denies_public_storage(self):
        with patch.dict("os.environ", {"GITHUB_REPOSITORY_OWNER": "example"}), \
                patch.object(collection.Store, "request", return_value={"private": False}):
            with self.assertRaises(ValueError):
                collection.Store("")

    def test_restore_fetches_only_allowed_blobs(self):
        store = object.__new__(collection.Store)
        tree = [{"path": name, "sha": name, "mode": "100644"} for name in [*collection.FILES, "other"]]
        blobs = [{"content": base64.b64encode((self.root / n).read_bytes())} for n in collection.FILES]
        store.request = Mock(side_effect=[{"object": {"sha": "parent"}}, {"tree": {"sha": "tree"}},
                                          {"truncated": False, "tree": tree}, *blobs])
        self.assertEqual(store.restore(self.root), ("parent", "tree"))
        self.assertNotIn("other", str(store.request.call_args_list))

    def test_save_keeps_existing_tree_and_requires_fast_forward(self):
        store = object.__new__(collection.Store)
        store.request = Mock(side_effect=[{"sha": "file"}] * 4 + [{"sha": "next"}, {"sha": "commit"}, {}])
        store.save(self.root, "parent", "tree")
        calls = store.request.call_args_list
        self.assertEqual(calls[-3].args[1]["base_tree"], "tree")
        self.assertEqual(calls[-2].args[1]["parents"], ["parent"])
        self.assertEqual(calls[-1].args, ("/git/refs/heads/donnees", {"sha": "commit", "force": False}, "PATCH"))

    def exported(self):
        (self.root / "ia/annonces").mkdir(parents=True)
        (self.root / "ia/index.json").write_text('{"a":1}')
        (self.root / "ia/annonces/1.json").write_text("{}")

    def test_restore_reads_the_private_profile_and_remembers_the_export(self):
        store = object.__new__(collection.Store)
        paths = [*collection.FILES, "profil.json", "ia/index.json", "ia/old.json"]
        tree = [{"path": name, "sha": name, "mode": "100644"} for name in paths]
        blobs = [{"content": base64.b64encode((self.root / n).read_bytes())} for n in collection.FILES]
        store.request = Mock(side_effect=[{"object": {"sha": "parent"}}, {"tree": {"sha": "tree"}},
                                          {"truncated": False, "tree": tree}, *blobs, {"content": base64.b64encode(b"{}")}])
        store.restore(self.root)
        self.assertEqual((self.root / "profil.json").read_text(), "{}")
        self.assertEqual(store.exported, {"ia/index.json", "ia/old.json"})

    def test_save_puts_the_export_in_the_same_commit_and_drops_old_pages(self):
        self.exported()
        store = object.__new__(collection.Store)
        store.exported = {"ia/index.json", "ia/old.json"}
        store.request = Mock(side_effect=[{"sha": "file"}] * 4 + [{"sha": "next"}, {"sha": "commit"}, {}])
        self.assertTrue(store.save(self.root, "parent", "tree"))
        entries = {entry["path"]: entry for entry in store.request.call_args_list[-3].args[1]["tree"]}
        self.assertEqual(entries["ia/index.json"]["content"], '{"a":1}')
        self.assertIn("ia/annonces/1.json", entries)
        self.assertIsNone(entries["ia/old.json"]["sha"])
        self.assertNotIn("profil.json", entries)

    def test_a_rejected_export_does_not_lose_the_snapshot(self):
        self.exported()
        store = object.__new__(collection.Store)
        store.request = Mock(side_effect=[{"sha": "file"}] * 4 + [OSError("refused"), {"sha": "next"}, {"sha": "commit"}, {}])
        self.assertFalse(store.save(self.root, "parent", "tree"))
        self.assertEqual({entry["path"] for entry in store.request.call_args_list[-3].args[1]["tree"]}, set(collection.FILES))

    def test_a_failed_export_keeps_saving_and_publishing(self):
        (self.root / "acces.mjs").write_text("gate")
        store = Mock()
        store.restore.return_value = ("parent", "tree")

        def run(args, **options):
            if "exporter_ia.cjs" in args:
                (self.root / "ia").mkdir()
                raise subprocess.CalledProcessError(1, args)
            return Mock(returncode=0)

        with patch("collection.subprocess.run", side_effect=run), redirect_stdout(StringIO()) as log:
            self.assertTrue(collection.build(self.root, store, self.root / "output"))
        store.save.assert_called_once_with(self.root, "parent", "tree")
        self.assertFalse((self.root / "ia").exists())
        self.assertIn("::warning::", log.getvalue())

    def test_the_site_gets_neither_the_export_nor_the_profile_nor_text_details(self):
        self.exported()
        (self.root / "profil.json").write_text("{}")
        listing = {"id": "test", "details": {"floor": {"value": 2, "quote": "2e étage"}}}
        (self.root / "catalogue.js").write_text(
            "window.CATALOGUE = " + json.dumps({"listings": [listing], "observedAt": "2026-01-01"}) + ";")
        with patch("collection.export"):
            _, output, _ = self.build(0, Mock())
        self.assertFalse((output / "ia").exists())
        self.assertFalse((output / "profil.json").exists())
        self.assertEqual(collection.decode((output / "catalogue.js").read_bytes(), "catalogue.js")["listings"], [{"id": "test"}])
        self.assertIn("details", (self.root / "catalogue.js").read_text())

    def build(self, returncode, store):
        (self.root / "acces.mjs").write_text("gate")
        store and setattr(store.restore, "return_value", ("parent", "tree"))
        output = self.root / "output"
        with patch("collection.subprocess.run", return_value=Mock(returncode=returncode)), \
                redirect_stdout(StringIO()) as log:
            return collection.build(self.root, store, output), output, log.getvalue()

    def test_a_failed_source_still_saves_and_builds_the_other_one(self):
        for returncode in (0, 1):
            with self.subTest(returncode=returncode):
                store = Mock()
                complete, output, log = self.build(returncode, store)
                self.assertEqual(complete, returncode == 0)
                store.save.assert_called_once_with(self.root, "parent", "tree")
                self.assertEqual((output / "_worker.js").read_text(), "gate")
                self.assertIn("introuvable", (output / "404.html").read_text())
                self.assertEqual((output / "catalogue.js").read_bytes(), (self.root / "catalogue.js").read_bytes())
                self.assertNotIn("test", log)
                shutil.rmtree(output)

    def test_an_invalid_snapshot_is_neither_saved_nor_built(self):
        store = Mock()
        (self.root / "catalogue.js").write_text("window.CATALOGUE = {};")
        with self.assertRaises(ValueError):
            self.build(1, store)
        store.save.assert_not_called()
        self.assertFalse((self.root / "output").exists())

    def test_a_check_without_storage_stops_on_a_source_error(self):
        with self.assertRaises(RuntimeError):
            self.build(1, None)

    def test_demo_cannot_replace_real_data(self):
        with self.assertRaises(ValueError):
            collection.decode(b'window.CATALOGUE = {"demo":true};', "catalogue.js")
