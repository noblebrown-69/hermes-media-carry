# Hermes Media Carry

![Hermes Media Carry — the last line holds the picture.](assets/banner.png)

> **The last line holds the picture.**
>
> If a tool rendered an image and the model forgot to paste the `MEDIA:` line, Media Carry appends that exact line so the file is shown.
>
> TOOL REPORTS IT · THE REPLY KEEPS IT · NOTHING IS INVENTED

## The problem

A local model renders an image, writes a careful analysis, and ends the reply
without the `MEDIA:/path/to/file.png` line the tool told it to paste. Desktop,
the phone UI and the API only render a `MEDIA:` line that appears in the
assistant text. A tool result alone is not shown, so the picture vanishes.

## The solution

Media Carry is a tiny, boring hook plugin:

- **`post_tool_call`** records `MEDIA:` paths printed by tools this turn, but
  only when the file exists on disk and is fresh (default: newer than 6 hours).
- **`transform_llm_output`** appends the newest missing path as the reply's
  last line if the model forgot it. If the reply already contains the path,
  nothing changes.
- **Reader tools are ignored** (skills, `read_*`, search, memory, `web_*`,
  browser, and similar prefixes). A skill that quotes an example `MEDIA:` line
  must not attach a file the turn never produced.
- **Never invents paths.** There is no guessing, no directory scan, no network
  and no model call. Pure Python stdlib.

If a turn rendered more than once, only the newest missing path is appended.

## Dashboard

![The Media Carry dashboard page: carry and skip counts, configuration, recent events and a simulated forgotten-MEDIA test.](assets/screenshot-dashboard.png)

Open **Media Carry** in the Hermes dashboard (`hermes dashboard`) for a live
view of this process:

- **Status:** how many replies were carried, how many already had the line,
  and how many paths were skipped (reader tool, stale file, missing file).
- **Configuration:** reader prefixes, max age and pending-turn cap.
- **Recent events:** basenames only — full paths stay out of the UI.
- **Controls:** **Refresh status** and **Simulate forgotten MEDIA** (runs in a
  temporary folder and always deletes it). The page has no destructive actions.

## Install

```bash
hermes plugins install https://github.com/noblebrown-69/hermes-media-carry --enable
```

Then restart the session or start a new one so the hooks are picked up.

## Configuration

Settings live under `plugins.entries.media-carry.settings` in your profile's
`config.yaml` (or the Desktop **Settings → Plugins → Media Carry** form):

```yaml
plugins:
  entries:
    media-carry:
      enabled: true
      settings:
        reader_prefixes: [skill, read_, search, session_, memory, web_, browser, fact, todo]
        max_age_seconds: 21600   # 6 hours
        max_keys: 200            # pending (session, turn) cap
```

## Dashboard API

Mounted at `/api/plugins/media-carry/` behind dashboard auth: `GET /overview`,
`POST /test` (temporary folder only, always cleaned up), `GET /banner`,
`GET /health`.

## Security model

- Hooks only read tool results and the final reply text. They write nothing
  to disk.
- A path is used only when it appeared in a tool result *this turn*, the file
  exists, and its modification time is within `max_age_seconds`.
- The dashboard overview is read-only. The test endpoint creates a file in a
  `TemporaryDirectory` and removes the directory before returning.
- Platforms: linux and macos (paths are absolute POSIX paths).

## Develop

```bash
python3 -m unittest discover -s tests -v                     # hook tests are stdlib-only
# dashboard route tests need FastAPI (the Hermes venv has it)
scripts/scrub-check.sh
hermes plugins validate --install-deps .
```

## License

MIT. See [LICENSE](LICENSE).
