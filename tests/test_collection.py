import base64
import json
from pathlib import Path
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

    def test_source_error_keeps_last_snapshot(self):
        store = Mock()
        with patch("collection.subprocess.run", return_value=Mock(returncode=1)):
            with self.assertRaises(RuntimeError):
                collection.build(self.root, store)
        store.save.assert_not_called()

    def test_demo_cannot_replace_real_data(self):
        with self.assertRaises(ValueError):
            collection.decode(b'window.CATALOGUE = {"demo":true};', "catalogue.js")
