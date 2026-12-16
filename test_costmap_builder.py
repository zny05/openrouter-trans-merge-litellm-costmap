import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import costmap_builder as builder


def model(identifier, output="text", endpoints=None):
    return {
        "id": identifier,
        "pricing": {"prompt": "0.000001", "completion": "0"},
        "architecture": {"input_modalities": ["text"], "output_modalities": [output]},
        "context_length": 1000,
        "top_provider": {"max_completion_tokens": None},
        "endpoints": endpoints or [],
    }


class BuilderTests(unittest.TestCase):
    def test_merge_local_raw_and_converted_without_network(self):
        official = {"official": {"mode": "chat"}, "openrouter/a": {"mode": "old"}}
        raw = {"data": [model("a"), model("b", "image")], "total_count": 2, "links": {"next": None}}
        converted = builder.convert_catalog(raw)
        for source in (raw, raw["data"], converted):
            with self.subTest(source_type=type(source)), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                inputs = [root / name for name in builder.FILES[:2]]
                inputs[0].write_text(json.dumps(source), encoding="utf-8")
                inputs[1].write_text(json.dumps(official), encoding="utf-8")
                before = [p.read_bytes() for p in inputs]
                with patch.object(builder.request, "urlopen", side_effect=AssertionError("network used")):
                    self.assertEqual(builder.merge_local(root), (2, 2, 1, 3))
                output = builder.parse_json((root / builder.FILES[3]).read_text(encoding="utf-8"))
                self.assertEqual(output["openrouter/a"], converted["openrouter/a"])
                self.assertEqual(output["official"], official["official"])
                self.assertEqual([p.read_bytes() for p in inputs], before)

    def test_merge_local_invalid_or_incomplete_preserves_files(self):
        invalid = [
            '{"data": NaN}', json.dumps({"data": [model("a"), model("a")]}),
            json.dumps({"data": [model("a")], "total_count": 2}),
            json.dumps({"data": [model("a")], "links": {"next": "next"}}),
            json.dumps({"data": [{"id": "a"}]}), json.dumps({"error": {}}),
        ]
        for source in invalid:
            with self.subTest(source=source[:60]), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                (root / builder.FILES[0]).write_text(source, encoding="utf-8")
                (root / builder.FILES[1]).write_text('{"official":{"mode":"chat"}}', encoding="utf-8")
                output = root / builder.FILES[3]
                output.write_text("original", encoding="utf-8")
                with self.assertRaises(ValueError):
                    builder.merge_local(root, overwrite=True)
                self.assertEqual(output.read_text(encoding="utf-8"), "original")
                self.assertFalse((root / builder.FILES[2]).exists())

    def test_merge_local_requires_inputs_and_respects_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(FileNotFoundError):
                builder.merge_local(root)
            (root / builder.FILES[0]).write_text(json.dumps({"data": [model("a")]}), encoding="utf-8")
            (root / builder.FILES[1]).write_text('{"official":{"mode":"chat"}}', encoding="utf-8")
            output = root / builder.FILES[2]
            output.write_text("original", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                builder.merge_local(root)
            self.assertEqual(output.read_text(encoding="utf-8"), "original")

    def test_merge_local_rejects_bad_official_and_output_alias(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / builder.FILES[0]
            source.write_text(json.dumps({"data": [model("a")]}), encoding="utf-8")
            official = root / builder.FILES[1]
            official.write_text('{"error":{}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                builder.merge_local(root)
            self.assertFalse((root / builder.FILES[3]).exists())
            official.write_text('{"official":{"mode":"chat"}}', encoding="utf-8")
            os.link(source, root / builder.FILES[2])
            before = source.read_bytes()
            with self.assertRaises(ValueError):
                builder.merge_local(root, overwrite=True)
            self.assertEqual(source.read_bytes(), before)

    def test_pagination_conversion_and_merge(self):
        calls = []

        def fetch(url):
            calls.append(url)
            if url == builder.LITELLM_URL:
                return {"official": {"mode": "embedding"}, "openrouter/a": {"old": True}}
            query = parse_qs(urlparse(url).query)
            self.assertEqual(query["output_modalities"], ["all"])
            if "offset" not in query:
                return {"data": [model("a")], "total_count": 2, "links": {"next": "next"}}
            self.assertEqual(query["offset"], ["1"])
            return {"data": [model("b", "image")], "total_count": 2, "links": {"next": None}}

        with tempfile.TemporaryDirectory() as temp:
            counts = builder.build(temp, fetch=fetch)
            self.assertEqual(counts, (2, 2, 1, 3))
            root = Path(temp)
            raw, official, converted, merged = [
                builder.parse_json((root / name).read_text(encoding="utf-8")) for name in builder.FILES
            ]
            self.assertEqual([x["id"] for x in raw["data"]], ["a", "b"])
            self.assertEqual(official["openrouter/a"], {"old": True})
            self.assertEqual(merged["openrouter/a"], converted["openrouter/a"])
            self.assertEqual(merged["official"], official["official"])
            self.assertEqual(converted["openrouter/b"]["mode"], "image_generation")
            self.assertEqual(converted["openrouter/a"]["input_cost_per_token"], 0.000001)
            self.assertNotIn("max_output_tokens", converted["openrouter/a"])
            self.assertEqual(len(calls), 3)

    def test_incomplete_or_duplicate_pages_fail_without_writes(self):
        for pages in [
            [{"data": [model("a")], "total_count": 2}, {"data": [], "total_count": 2}],
            [{"data": [model("a")], "total_count": 2}, {"data": [model("a")], "total_count": 2}],
            [{"data": [model("a")], "total_count": 2}, {"data": [model("b")], "total_count": 3}],
        ]:
            with self.subTest(pages=pages), tempfile.TemporaryDirectory() as temp:
                responses = iter(pages)
                with self.assertRaises(ValueError):
                    builder.build(temp, fetch=lambda url: next(responses))
                self.assertEqual(list(Path(temp).iterdir()), [])

    def test_failed_download_and_overwrite_guard_preserve_files(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / builder.FILES[0]
            target.write_text("original", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                builder.build(temp, fetch=lambda url: self.fail("must not fetch"))
            def fetch(url):
                if url == builder.LITELLM_URL:
                    raise RuntimeError("offline")
                return {"data": [model("a")], "total_count": 1}
            with self.assertRaises(RuntimeError):
                builder.build(temp, overwrite=True, fetch=fetch)
            self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_nonchat_modes_and_unknown_mode(self):
        models = [model("embedding", "embeddings"), model("speech", "speech"),
                  model("decision", "decisions"), model("unknown", "unknown")]
        models[1]["context_length"] = 0
        models[1]["top_provider"]["context_length"] = 0
        models.append(model("image", "image"))
        models[-1]["pricing"]["image_output"] = "0.02"
        models.append(model("rerank", "rerank"))
        models[-1]["pricing"]["request"] = "0.001"
        converted = builder.convert_catalog({"data": models})
        self.assertEqual(converted["openrouter/embedding"]["mode"], "embedding")
        self.assertEqual(converted["openrouter/speech"]["mode"], "audio_speech")
        self.assertEqual(converted["openrouter/decision"]["mode"], "decisions")
        self.assertNotIn("mode", converted["openrouter/unknown"])
        self.assertNotIn("max_input_tokens", converted["openrouter/speech"])
        self.assertEqual(converted["openrouter/image"]["output_cost_per_image"], 0.02)
        self.assertNotIn("input_cost_per_request", converted["openrouter/rerank"])

    def test_invalid_json_and_official_map_are_rejected(self):
        for value in ('{"x": 1, "x": 2}', '{"x": NaN}', '{"x": 1e999}'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                builder.parse_json(value)
        for value in ({}, {"x": 1}, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                builder.validate_official(value)


if __name__ == "__main__":
    unittest.main()
