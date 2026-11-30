# Changelog

## 0.1.2 — never shadow Hermes modules

- **No more `sys.path` edits.** The dashboard API used to put the plugin folder
  first on `sys.path` so it could import `hermes_media_carry`, and the root
  `__init__.py` did the same when loaded as a bare module. In a long-lived
  dashboard process that let the plugin's `dashboard/`, `tests/` and `scripts/`
  folders answer later imports of those names. The dashboard now loads the
  library by path under a private, per-install module name; the plugin entry
  uses package-relative imports only. The bare-module fallback is gone.
- **Regression test.** `tests/test_no_shadowing.py` loads the plugin the way the
  gateway and the dashboard do, in a fresh interpreter, and checks that
  `sys.path` is untouched and that `cli` and other core names still resolve to
  Hermes. Static guards fail the build on any importable top-level module or
  `sys.path` edit in shipped code.

## 0.1.1 — catalog review fixes

- **Bounded MEDIA scan.** The old single lazy regex rescanned the rest of a
  whitespace-free run from every `MEDIA:` and went quadratic (about 25 s on a
  200 KB `MEDIA:/` run). The scan is now one linear pass, paths are capped at
  1024 characters, and a result with more than 50 `MEDIA:` markers is skipped.
  Timing tests cover 200 KB inputs.
- **Dashboard sees real carries.** The hooks persist counters and the last 50
  events (basenames only) to `plugin-data/media-carry/events.json` under the
  active profile (flock + atomic replace, best effort, never breaks a hook).
  The dashboard reads that file instead of its own process memory. The
  "Pending turns" tile, which only the gateway process could know, is replaced
  by an "Outside media folders" count.
- **Simulate is a dry run.** The dashboard test no longer adds to the counters.
- **Shell and MCP output confined.** New `confined_prefixes` (default
  `terminal`, `mcp_`) and `media_roots` settings: those tools' paths are
  carried only from Hermes' media cache folders or `media_roots`, after
  resolving symlinks. If you carry renders from your own shell script, add its
  output folder to `media_roots`.

## 0.1.0 — first release

- Two hooks: `post_tool_call` records fresh `MEDIA:<path>` lines from non-reader
  tools; `transform_llm_output` appends the newest missing path as the reply's
  last line when the model forgot it. Never invents paths.
- Configurable reader-tool prefixes, max file age (default 6 hours) and
  in-memory pending-turn cap.
- Dashboard page (`/media-carry`): artwork, carry / skip counts, recent
  events (basenames only), configuration, Refresh, and a simulated
  forgotten-MEDIA test that uses a temporary folder and always cleans it up.
- Illustrated README: banner and dashboard screenshot.
