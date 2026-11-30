"""Unit tests for Media Carry hooks and settings."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from helpers import EVENTS_FILE, HERMES_HOME, clear_events  # sets sys.path and HERMES_HOME first

from hermes_media_carry import hooks, store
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
        clear_events()
        self.tmp = tempfile.TemporaryDirectory(prefix="mc-test-")
        self.addCleanup(self.tmp.cleanup)
        # The temp folder is a configured media root so terminal-sourced paths stay carryable.
        self.cfg = load_settings(overrides={"media_roots": [self.tmp.name]})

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
                                tool_name="image_render", settings=self.cfg)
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


class ScanTests(unittest.TestCase):
    """Teknium review point 1: the MEDIA scan must stay linear on hostile input."""

    def test_200kb_marker_run_is_fast(self):
        blob = "MEDIA:/" * (200_000 // len("MEDIA:/"))
        start = time.perf_counter()
        self.assertEqual(hooks.media_paths(blob), [])
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_200kb_path_run_without_extension_is_fast(self):
        blob = "MEDIA:/" + "a" * 200_000
        start = time.perf_counter()
        self.assertEqual(hooks.media_paths(blob), [])
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_200kb_flood_through_the_hook_is_fast_and_ignored(self):
        hooks.reset_state()
        blob = json.dumps({"output": "MEDIA:/" * (200_000 // 7)})
        start = time.perf_counter()
        hooks.on_post_tool_call(result=blob, session_id="s", turn_id="t", tool_name="image_render",
                                settings=load_settings())
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(hooks.pending_count(), 0)

    def test_lazy_semantics_kept(self):
        self.assertEqual(hooks.media_paths("MEDIA:/a/b.png,MEDIA:/c/d.jpg)"), ["/a/b.png", "/c/d.jpg"])
        self.assertEqual(hooks.media_paths("MEDIA:/x.png.bak"), ["/x.png"])
        self.assertEqual(hooks.media_paths("MEDIA:relative.png MEDIA:/.png"), [])

    def test_path_length_cap(self):
        ok = "/" + "d" * 1000 + ".png"
        too_long = "/" + "d" * 1100 + ".png"
        self.assertEqual(hooks.media_paths(f"MEDIA:{ok}"), [ok])
        self.assertEqual(hooks.media_paths(f"MEDIA:{too_long}"), [])

    def test_result_with_more_than_50_markers_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            imgs = [_png(tmp, f"{i}.png") for i in range(51)]
            cfg = load_settings()
            hooks.reset_state()
            hooks.on_post_tool_call(result=_result(*imgs), session_id="s", turn_id="flood",
                                    tool_name="image_render", settings=cfg)
            self.assertIsNone(hooks.on_transform_llm_output(response_text="x", session_id="s", turn_id="flood"))
            hooks.on_post_tool_call(result=_result(*imgs[:50]), session_id="s", turn_id="ok",
                                    tool_name="image_render", settings=cfg)
            out = hooks.on_transform_llm_output(response_text="x", session_id="s", turn_id="ok")
            self.assertTrue(out.endswith("MEDIA:" + imgs[49]))


class ConfinedToolTests(unittest.TestCase):
    """Recommended point: shell / MCP text may only carry from media folders."""

    def setUp(self):
        hooks.reset_state()
        self.tmp = tempfile.TemporaryDirectory(prefix="mc-conf-")
        self.addCleanup(self.tmp.cleanup)

    def _carried(self, path: str, tool: str, cfg: Settings, turn: str) -> bool:
        hooks.on_post_tool_call(result=f"MEDIA:{path}", session_id="s", turn_id=turn, tool_name=tool, settings=cfg)
        return hooks.on_transform_llm_output(response_text="r", session_id="s", turn_id=turn) is not None

    def test_terminal_path_outside_media_folders_is_refused(self):
        img = _png(self.tmp.name, "private.png")
        cfg = load_settings()
        self.assertFalse(self._carried(img, "terminal", cfg, "t1"))
        self.assertFalse(self._carried(img, "mcp_files_read", cfg, "t2"))
        self.assertEqual(hooks.stats()["root_skipped"], 2)
        self.assertTrue(self._carried(img, "image_render", cfg, "t3"))  # not a confined tool

    def test_hermes_cache_folder_is_allowed(self):
        cache = HERMES_HOME / "cache" / "images"
        cache.mkdir(parents=True, exist_ok=True)
        img = _png(str(cache), "mcp-render.png")
        self.addCleanup(os.unlink, img)
        self.assertTrue(self._carried(img, "mcp_comfy_render", load_settings(), "t4"))

    def test_media_roots_allow_and_symlinks_are_resolved(self):
        roots = os.path.join(self.tmp.name, "renders")
        os.mkdir(roots)
        outside = os.path.join(self.tmp.name, "secret")
        os.mkdir(outside)
        cfg = load_settings(overrides={"media_roots": [roots]})
        self.assertTrue(self._carried(_png(roots, "ok.png"), "terminal", cfg, "t5"))
        link = os.path.join(roots, "link.png")
        os.symlink(_png(outside, "private.png"), link)
        self.assertFalse(self._carried(link, "terminal", cfg, "t6"))
        dotdot = os.path.join(roots, "..", "secret", "private.png")
        self.assertFalse(self._carried(dotdot, "terminal", cfg, "t7"))

    def test_prefix_sibling_folder_is_not_inside_root(self):
        roots = os.path.join(self.tmp.name, "out")
        sibling = os.path.join(self.tmp.name, "out-private")
        os.mkdir(roots)
        os.mkdir(sibling)
        cfg = load_settings(overrides={"media_roots": [roots]})
        self.assertFalse(self._carried(_png(sibling), "terminal", cfg, "t8"))

    def test_empty_confined_list_turns_the_check_off(self):
        cfg = load_settings(overrides={"confined_prefixes": []})
        self.assertEqual(cfg.confined_prefixes, ())
        self.assertTrue(self._carried(_png(self.tmp.name), "terminal", cfg, "t9"))

    def test_settings_parse_roots(self):
        cfg = load_settings(overrides={"media_roots": "~/renders, relative/dir, /abs"})
        self.assertEqual(cfg.media_roots, (os.path.expanduser("~/renders"), "/abs"))
        self.assertEqual(load_settings().confined_prefixes, ("terminal", "mcp_"))


class PersistedStatsTests(unittest.TestCase):
    """Teknium review point 2: hooks persist stats for the dashboard process."""

    def setUp(self):
        hooks.reset_state()
        clear_events()
        self.tmp = tempfile.TemporaryDirectory(prefix="mc-store-")
        self.addCleanup(self.tmp.cleanup)

    def test_hooks_write_events_json_under_plugin_data(self):
        img = _png(self.tmp.name, "shown.png")
        hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="p1",
                                tool_name="image_render", settings=load_settings())
        hooks.on_transform_llm_output(response_text="r", session_id="s", turn_id="p1")
        raw = json.loads(EVENTS_FILE.read_text())
        self.assertEqual(raw["stats"]["carried"], 1)
        self.assertEqual(raw["history"][-1]["basename"], "shown.png")
        self.assertNotIn(self.tmp.name, EVENTS_FILE.read_text())  # basenames only, no full paths
        self.assertNotIn('"s"', EVENTS_FILE.read_text())  # no session ids
        # A fresh reader (the dashboard process) sees the same numbers.
        self.assertEqual(store.load()["stats"]["carried"], 1)

    def test_dry_run_does_not_persist(self):
        img = _png(self.tmp.name)
        with hooks.dry_run():
            hooks.on_post_tool_call(result=_result(img), session_id="s", turn_id="d1",
                                    tool_name="image_render", settings=load_settings())
            self.assertIsNotNone(hooks.on_transform_llm_output(response_text="r", session_id="s", turn_id="d1"))
        self.assertFalse(EVENTS_FILE.exists())

    def test_counts_accumulate_and_history_is_capped(self):
        store.append([{"action": "carried", "basename": f"{i}.png", "reason": "", "ts": time.time()}
                      for i in range(store.HISTORY_CAP + 10)])
        store.append([{"action": "root_skipped", "basename": "x.png", "reason": "", "ts": time.time()}])
        state = store.load()
        self.assertEqual(state["stats"]["carried"], store.HISTORY_CAP + 10)
        self.assertEqual(state["stats"]["root_skipped"], 1)
        self.assertEqual(len(state["history"]), store.HISTORY_CAP)

    def test_corrupt_file_reads_as_zero_and_is_repaired(self):
        EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        EVENTS_FILE.write_text("{not json")
        self.assertEqual(store.load()["stats"]["carried"], 0)
        store.append([{"action": "carried", "basename": "a.png", "reason": "", "ts": time.time()}])
        self.assertEqual(store.load()["stats"]["carried"], 1)

    def test_every_hook_action_is_a_stat_key(self):
        import inspect
        src = inspect.getsource(hooks)
        import re as _re
        actions = set(_re.findall(r'_event\("([a-z_]+)"', src))
        self.assertTrue(actions)
        self.assertLessEqual(actions, set(store.STAT_KEYS))


if __name__ == "__main__":
    unittest.main()
