import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import costmap_app
import costmap_builder


MODEL = {
    "id": "vendor/model",
    "pricing": {"prompt": "0.001", "completion": "0"},
    "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    "context_length": 1000,
}
RAW = {"data": [MODEL], "total_count": 1}
OFFICIAL = {"official-model": {"mode": "chat"}}


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = costmap_app.App()
        self.app.withdraw()
        self.addCleanup(self.app.close)
        self.app.directory.set(self.temp.name)
        self.app.refresh_status()

    def wait_for_worker(self):
        deadline = time.monotonic() + 5
        while self.app.busy and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.01)
        self.assertFalse(self.app.busy, "工作线程未完成")

    def test_default_directory_for_source_and_frozen_app(self):
        self.assertEqual(costmap_app.default_directory(), Path(costmap_app.__file__).resolve().parent)
        with patch.object(costmap_app.sys, "frozen", True, create=True), \
             patch.object(costmap_app.sys, "executable", str(Path(self.temp.name) / "app.exe")):
            self.assertEqual(costmap_app.default_directory(), Path(self.temp.name).resolve())

    def test_about_details(self):
        with patch.object(costmap_app.messagebox, "showinfo") as showinfo:
            self.app.show_about()
        text = showinfo.call_args.args[1]
        for value in ("BG5CGQ", "zny05@hotmail.com", "2026/12/16", "2.1.0"):
            self.assertIn(value, text)

    def test_individual_downloads_write_validated_catalogs(self):
        with patch.object(costmap_app, "fetch_openrouter", return_value=RAW), \
             patch.object(costmap_app, "fetch_json", return_value=OFFICIAL):
            self.app.start("openrouter")
            self.wait_for_worker()
            self.app.start("litellm")
            self.wait_for_worker()
        root = Path(self.temp.name)
        self.assertEqual(costmap_builder.parse_json((root / costmap_builder.FILES[0]).read_text(encoding="utf-8")), RAW)
        self.assertEqual(costmap_builder.parse_json((root / costmap_builder.FILES[1]).read_text(encoding="utf-8")), OFFICIAL)
        self.assertIn("已存在", self.app.statuses["openrouter"].get())
        self.assertIn("已存在", self.app.statuses["litellm"].get())
        self.assertFalse((root / costmap_builder.FILES[3]).exists())

    def test_build_updates_statistics_and_output(self):
        def fake_build(directory, overwrite, progress):
            def fetch(url):
                return OFFICIAL if url == costmap_builder.LITELLM_URL else RAW
            return costmap_builder.build(directory, overwrite, progress, fetch)

        with patch.object(costmap_app, "build", side_effect=fake_build):
            self.app.start("build")
            self.wait_for_worker()
        merged = costmap_builder.parse_json(
            (Path(self.temp.name) / costmap_builder.FILES[3]).read_text(encoding="utf-8"))
        self.assertEqual(set(merged), {"official-model", "openrouter/vendor/model"})
        self.assertIn("合并后总数：2", self.app.statistics.get())

    def test_direct_merge_keeps_inputs_and_only_confirms_outputs(self):
        root = Path(self.temp.name)
        for path, data in zip(costmap_builder.FILES[:2], (RAW, OFFICIAL)):
            (root / path).write_text(json.dumps(data), encoding="utf-8")
        before = [(root / path).read_bytes() for path in costmap_builder.FILES[:2]]
        (root / costmap_builder.FILES[3]).write_text("old", encoding="utf-8")
        with patch.object(costmap_app.messagebox, "askyesno", return_value=True) as confirm, \
             patch.object(costmap_builder.request, "urlopen", side_effect=AssertionError("network used")):
            self.app.start("merge")
            self.wait_for_worker()
        self.assertIn(costmap_builder.FILES[3], confirm.call_args.args[1])
        self.assertNotIn(costmap_builder.FILES[0], confirm.call_args.args[1])
        self.assertEqual([(root / path).read_bytes() for path in costmap_builder.FILES[:2]], before)
        self.assertIn("合并后总数：2", self.app.statistics.get())

    def test_failures_preserve_files_and_reenable_controls(self):
        path = Path(self.temp.name) / costmap_builder.FILES[1]
        path.write_text("original", encoding="utf-8")
        with patch.object(costmap_app.messagebox, "askyesno", return_value=True), \
             patch.object(costmap_app.messagebox, "showerror") as showerror, \
             patch.object(costmap_app, "fetch_json", side_effect=RuntimeError("offline")):
            self.app.start("litellm")
            self.wait_for_worker()
        self.assertEqual(path.read_text(encoding="utf-8"), "original")
        self.assertEqual(str(self.app.start_button["state"]), "normal")
        showerror.assert_called_once()

    def test_refusing_overwrite_does_not_start_download(self):
        (Path(self.temp.name) / costmap_builder.FILES[0]).write_text("original", encoding="utf-8")
        with patch.object(costmap_app.messagebox, "askyesno", return_value=False), \
             patch.object(costmap_app, "fetch_openrouter") as fetch:
            self.app.start("openrouter")
        self.assertFalse(self.app.busy)
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
