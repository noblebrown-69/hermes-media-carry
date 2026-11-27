"""Unit tests for Media Carry hooks and settings."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from helpers import ROOT  # noqa: F401 — puts the plugin on sys.path

from hermes_media_carry import hooks
from hermes_media_carry.config import Settings, load_settings


def _png(dirpath: str, name: str = "a.png", mtime: float | None = None) -> str:
    path = os.path.join(dirpath, name)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _result(*paths: str) -> str:
    body = "render log\n" + "\n".join(f"MEDIA:{p}" for p in paths) + "\n"
    return json.dumps({"output": body, "exit_code": 0})


class HookTests(unittest.TestCase):
    def setUp(self):
        hooks.reset_state()
        self.tmp = tempfile.TemporaryDirectory(prefix="mc-test-")
        self.addCleanup(self.tmp.cleanup)
        self.cfg = load_settings()

    def test_appends_missing(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t1",
                                tool_name="image_render", settings=self.cfg)
        out = hooks.on_transform_llm_output(response_text="Analysis here.", session_id="s", turn_id="t1")
        self.assertIsNotNone(out)
        self.assertTrue(out.endswith("\n\nMEDIA:" + img))
        self.assertEqual(hooks.stats()["carried"], 1)

    def test_no_change_when_present(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t2",
                                tool_name="image_render", settings=self.cfg)
        self.assertIsNone(
            hooks.on_transform_llm_output(response_text=f"x\nMEDIA:{img}", session_id="s", turn_id="t2")
        )
        self.assertEqual(hooks.stats()["already_present"], 1)

    def test_multi_render_keeps_newest(self):
        first = _png(self.tmp.name, "first.png")
        time.sleep(0.02)
        second = _png(self.tmp.name, "second.png")
        hooks.on_post_tool_call(result=_result(first, second), session_id="s", turn_id="t-multi",
                                tool_name="image_render", settings=self.cfg)
        out = hooks.on_transform_llm_output(response_text="Two renders.", session_id="s", turn_id="t-multi")
        self.assertTrue(out.endswith("\n\nMEDIA:" + second))
        self.assertNotIn(first, out.split("MEDIA:")[-1])

    def test_second_call_same_turn_appends_newer(self):
        first = _png(self.tmp.name, "one.png")
        hooks.on_post_tool_call(result=_result(first), session_id="s", turn_id="t-seq",
                                tool_name="image_render", settings=self.cfg)
        second = _png(self.tmp.name, "two.png")
        hooks.on_post_tool_call(result=_result(second), session_id="s", turn_id="t-seq",
                                tool_name="image_render", settings=self.cfg)
        out = hooks.on_transform_llm_output(response_text="ok", session_id="s", turn_id="t-seq")
        self.assertTrue(out.endswith("\n\nMEDIA:" + second))

    def test_empty_and_non_str_input(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t-empty",
                                tool_name="image_render", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="", session_id="s", turn_id="t-empty"))
        self.assertIsNone(hooks.on_transform_llm_output(response_text=None, session_id="s", turn_id="t-empty"))  # type: ignore[arg-type]
        # Pending path is still available for a later string reply.
        out = hooks.on_transform_llm_output(response_text="later", session_id="s", turn_id="t-empty")
        self.assertTrue(out.endswith("\n\nMEDIA:" + img))
        self.assertEqual(hooks.media_paths({"output": f"MEDIA:{img}"}), [img])
        self.assertEqual(hooks.media_paths(None), [])

    def test_extensions(self):
        names = ["a.png", "b.jpg", "c.jpeg", "d.webp", "e.gif", "f.mp4", "g.webm", "h.mov", "I.PNG"]
        for name in names:
            hooks.reset_state()
            path = _png(self.tmp.name, name)
            hooks.on_post_tool_call(result=f"MEDIA:{path}", session_id="s", turn_id=name,
                                    tool_name="terminal", settings=self.cfg)
            out = hooks.on_transform_llm_output(response_text="see", session_id="s", turn_id=name)
            self.assertIsNotNone(out, name)
            self.assertTrue(out.endswith("MEDIA:" + path), name)
        # A non-media suffix is ignored.
        hooks.reset_state()
        other = os.path.join(self.tmp.name, "notes.txt")
        Path(other).write_text("x")
        hooks.on_post_tool_call(result=f"MEDIA:{other}", session_id="s", turn_id="txt",
                                tool_name="terminal", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="see", session_id="s", turn_id="txt"))

    def test_session_and_turn_isolation(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s1", turn_id="t1",
                                tool_name="image_render", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="hi", session_id="s2", turn_id="t1"))
        self.assertIsNone(hooks.on_transform_llm_output(response_text="hi", session_id="s1", turn_id="t2"))
        out = hooks.on_transform_llm_output(response_text="hi", session_id="s1", turn_id="t1")
        self.assertTrue(out.endswith("\n\nMEDIA:" + img))

    def test_missing_file_ignored(self):
        hooks.on_post_tool_call(result="MEDIA:/nope/x.png", session_id="s", turn_id="t5",
                                tool_name="terminal", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="hi", session_id="s", turn_id="t5"))
        self.assertEqual(hooks.stats()["missing_skipped"], 1)

    def test_reader_tool_and_stale_file_ignored(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t6",
                                tool_name="skill_view", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="hi", session_id="s", turn_id="t6"))
        self.assertEqual(hooks.stats()["reader_skipped"], 1)
        old = _png(self.tmp.name, "old.png", mtime=1)
        hooks.on_post_tool_call(result=f"MEDIA:{old}", session_id="s", turn_id="t7",
                                tool_name="terminal", settings=self.cfg)
        self.assertIsNone(hooks.on_transform_llm_output(response_text="hi", session_id="s", turn_id="t7"))
        self.assertEqual(hooks.stats()["stale_skipped"], 1)

    def test_settings_override_reader_prefix_and_age(self):
        img = _png(self.tmp.name)
        tight = Settings(reader_prefixes=("image_",), max_age_seconds=1, max_keys=10)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t8",
                                tool_name="image_render", settings=tight)
        self.assertEqual(hooks.stats()["reader_skipped"], 1)
        # Age window of 1 second: a just-written file is fresh.
        hooks.reset_state()
        fresh = Settings(reader_prefixes=(), max_age_seconds=60, max_keys=10)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="t9",
                                tool_name="image_render", settings=fresh)
        self.assertIsNotNone(hooks.on_transform_llm_output(response_text="ok", session_id="s", turn_id="t9"))

    def test_load_settings_defaults_and_parsing(self):
        d = load_settings()
        self.assertEqual(d.max_age_seconds, 21600)
        self.assertEqual(d.max_keys, 200)
        self.assertTrue(d.is_reader_tool("web_extract"))
        self.assertFalse(d.is_reader_tool("image_render"))
        custom = load_settings(overrides={"reader_prefixes": "foo, bar", "max_age_seconds": "9", "max_keys": 0})
        self.assertEqual(custom.reader_prefixes, ("foo", "bar"))
        self.assertEqual(custom.max_age_seconds, 9)
        self.assertEqual(custom.max_keys, 1)  # minimum 1

    def test_fallback_turn_id_empty(self):
        img = _png(self.tmp.name)
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="",
                                tool_name="image_render", settings=self.cfg)
        out = hooks.on_transform_llm_output(response_text="ok", session_id="s", turn_id="later")
        self.assertTrue(out.endswith("\n\nMEDIA:" + img))


if __name__ == "__main__":
    unittest.main()
