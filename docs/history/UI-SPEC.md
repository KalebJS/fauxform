# fauxform workbench — UI spec

Replace the current annotator with a single-page local workbench that covers the whole loop: **pick a PDF → draw fields → configure generators → run the batch → review before/after crops → iterate**. Same command (`fauxform serve --config X --port N`), same local-only constraints.

## Hard constraints

- Vanilla JS + CSS in one `HTML` string. No build step, no CDN, no external URLs of any kind (assert this in a test).
- Deps stay: fastapi, uvicorn, pymupdf, pillow. Nothing new.
- Every existing test must keep passing (21 at last count). Do not regress the masking paths.
- All coordinates are **PDF points, top-left origin**. The page image is rendered server-side; the browser only scales for display.
- Long operations (the batch run) must not block the event loop: run in a worker thread with an in-memory job registry, polled by the browser.

## Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│ fauxform   [config: tmpcheck/kaleb_acct.yaml]  [Save] [Reload]  ● ok  │  header
├───────────────────────────────────────────────┬──────────────────────┤
│ [PDF ▾] [page 1] [−] [fit] [1:1] [+]          │  Fields | Run | Review│  tabs
│                                               │                      │
│            page image + canvas                │   tab content        │
│                                               │                      │
└───────────────────────────────────────────────┴──────────────────────┘
```

Header: app name, editable config path, Save, Reload, a status chip (idle / saving / running / error) and a toast area.

## Left pane — document

- Toolbar: PDF `<select>` (from `/api/pdfs`), page number, zoom `−` / fit / `1:1` / `+` (25 %–400 %), and the current box readout `Box (pt): x0, y0, x1, y1`.
- The page `<img>` is rendered at config dpi and displayed at `zoom × fitScale`. Canvas overlays it at the same displayed size.
- Drawing:
  - drag on empty space → new field box; on release it is appended to the field list with `name: field_N`, `kind: text`, `generator: person_name`.
  - click a box → select (solid outline + dimmed fill); its row is highlighted in the Fields tab.
  - drag inside the selected box → move.
  - drag the bottom-right handle (8 px square) → resize.
  - `Delete`/`Backspace` deletes the selected box **only when focus is not in an input/select/textarea**.
  - `Esc` deselects.
- Boxes are clickable at any zoom; hit-testing uses displayed coordinates converted back to points.

**Coordinate conversion must be exact** — this is the bug that makes an annotator useless:

```js
const disp = img.getBoundingClientRect();        // displayed size, css px
const sx = naturalWidth / disp.width;            // css px → image px
const sy = naturalHeight / disp.height;
const pt = (cssX, cssY) => [
  (cssX - disp.left) * sx * 72 / dpi,
  (cssY - disp.top)  * sy * 72 / dpi,
];
```

Test it by asserting a box drawn at a known displayed position round-trips to the expected points within 0.5 pt.

## Right pane — tabs

### Fields

One card per field, ordered by list order:

- name (text), kind (`text|blank|region|overlay_image`), generator type (select).
- Generator params shown conditionally: `key`, `separator` + `groups` (digits), `format` + `min_age`/`max_age` (date), `choices` (pick), `value` (constant), `image` path (overlay_image).
- `verify` checkbox, `erase_graphics` select for region.
- Per-card actions: select (click card), duplicate, delete.
- Buttons: `Add field at page centre`, `Sort by y then x`, `Clear all`.
- Changes are local until **Save**; mark the header chip `unsaved` and enable Save. `Ctrl/Cmd+S` saves.

### Run

- Input directory (default: the reference PDF's directory) with a `Scan` button → checklist of `*.pdf` in that directory. Reference PDF is checked off by default, and files already masked (`*.masked.pdf`) are excluded.
- Seed (number), output directory (default `./out`).
- `Run batch` → `POST /api/run`, then poll `GET /api/run/{id}` every 800 ms.
- Live table: input, status badge (queued/running/done/error), fields masked, warnings, elapsed. Errors show the exception line in a `<details>`.
- On finish: summary line (`n/m documents, k warnings`) and a `Review results →` button that switches to the Review tab and loads that out dir.

### Review

- Out dir field + `Load` (default: last run's out dir).
- Table: checkbox | doc | field | before | after | `old → new`.
- Crops come from `GET /api/crop?pdf=…&page=…&box=…&dpi=200&pad=4` (PNG, cached in-browser by URL).
- Click a crop → lightbox at 2× with the field's manifest JSON underneath; `Esc` closes.
- `Hide reviewed` toggle and a `n / N reviewed` counter (localStorage keyed by out dir + doc + field).

## API (keep `/api/pdfs`, `/api/page`, `/api/config` compatible)

| method | path | contract |
|---|---|---|
| GET | `/api/pdfs?dir=` | `[{path, name}]`, `*.pdf`, excludes `*.masked.pdf`, sorted |
| GET | `/api/page?pdf=&page=&dpi=` | PNG |
| GET | `/api/crop?pdf=&page=&box=x0,y0,x1,y1&dpi=&pad=` | PNG crop, clamped to page |
| GET | `/api/config` | full config as JSON (`{path, name, reference:{pdf,page,dpi}, defaults:{…}, fields:[…]}`) |
| POST | `/api/config` | accept that same JSON, validate through the existing loader, write YAML, return `{ok:true,path}`; 400 with `{ok:false,error}` on invalid |
| POST | `/api/run` | `{inputs:[str], seed:int, out:str}` → `{job_id}`; 400 if no fields or no inputs |
| GET | `/api/run/{job_id}` | `{state:"running"|"done"|"error", out, started, docs:[{input,status,fields,warnings,error,elapsed_s}]}` |
| POST | `/api/job/{job_id}/cancel` | best-effort stop between documents |

The run worker calls the same `process_document`-level code path the CLI uses — do not fork a second implementation. If the CLI's loop is not factored for reuse, factor it into `fauxform/runner.py` with a small callback, and have both CLI and server call it.

## Errors

- Any endpoint error → JSON `{ok:false,error:"..."}` with a non-200 status; the UI shows a toast and keeps working.
- Invalid config on Save → the server's validation message verbatim, no traceback.
- Missing config path on startup → the app still loads with an empty field list and a banner `no config loaded`.

## Tests (`tests/test_workbench.py`)

Use `fastapi.testclient.TestClient`:

1. `GET /` → 200, contains `id="doc"`, `id="canvas"`, `id="tab-fields"`, `id="tab-run"`, `id="tab-review"`, `id="runbtn"`, `id="reviewtable"`; and contains no `http://` / `https://` substrings.
2. `GET /api/pdfs` on a tmp dir with 3 PDFs (one `*.masked.pdf`) → 2 entries.
3. `GET /api/page` → PNG magic bytes, width proportional to dpi.
4. `GET /api/crop` with a box near the page edge and `pad=8` → 200, PNG, and dimensions clamped to the page (no exception).
5. `GET /api/config` → JSON with `fields` list; `POST /api/config` with an extra field → YAML on disk contains it; `POST` with `kind:"bogus"` → 400 and `ok:false`.
6. `POST /api/run` with one input → poll until `state=="done"` (timeout 60 s), assert one doc row with `fields >= 1` and an output PDF that exists and whose text no longer contains the old value.
7. `POST /api/run` with `fields: []` → 400.

## Verification to paste

1. `pytest -q` summary (all tests, old and new).
2. The full HTML byte length and the id checks.
3. A real run over `tmpcheck/` with seed 4, listing the output dir and one manifest line.
4. A note on how coordinate conversion was verified.

## Rules

Local commits only, never push, nothing outside `~/git/fauxform`. Kill any server you start. If you cannot implement something, leave a `TODO(ui):` in the code and say so in NOTES.md rather than faking it.
