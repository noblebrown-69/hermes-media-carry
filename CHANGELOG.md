# Changelog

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
