# formmask-api

FastAPI backend for the alpha SPA and batch runs.

```bash
formmask-api --config examples/form4471c.yaml --port 8765
# or
python -m formmask_api --config examples/form4471c.yaml
```

The API binds a loopback address only; `--host` rejects anything else because
the routes expose unauthenticated local-path reads and writes. `app.py` contains
the routes and `jobs.py` holds background job state. The app is API-only:
`GET /` returns a small JSON hint rather than a page. The alpha React SPA in
`apps/web` consumes the `/api/*` routes; CORS is preconfigured for Vite on port
5173, so run `pnpm --dir apps/web run dev` alongside it.

## Path and trust model

This is a single-user local tool, not a multi-tenant service. Any client that
can reach the loopback port can read or write any path the API process can
access: `GET`/`POST /api/config?path=`, `GET /api/pdfinfo?pdf=`,
`GET /api/page`/`/api/crop?pdf=`, the `config`/`out` fields on `/api/pii` and
`/api/pii/accept`, `/api/pii/queue?out=`, and the `config`/`inputs`/`out` fields
on `/api/run`. There is no authentication and no filesystem allowlist.

Do not bind the API to a non-loopback interface or put it behind a proxy that
exposes it to other users. If stronger isolation is needed, run it as a
dedicated unprivileged user or container with only the document directories
mounted, and add a deployment-level root check.

Alpha additions:

- `GET /api/pdfinfo?pdf=` — page count, page sizes, rotation and labels.
- `GET /api/config?path=` — read a specific config without changing the active
  config; the response includes `valid` and `validation_error`.
- `POST /api/config?path=` — validate and save a config; a successful save makes
  it the active config.
- `POST /api/projects` — create and activate a config from
  `{pdf, name?, path?, dpi?, pages?}`. `pages` maps page types to reference
  pages; omit it for a single `page_1` type.
- `POST /api/run` — `{config?, inputs, seed, out?, allow_unrecognized?,
  require_registration?, require_page_types?}` runs a batch.
  `allow_unrecognized` accepts unmatched pages (for example an unrecognized cover page)
  instead of failing verification; `require_registration` fails field pages
  that fall back to identity registration; `require_page_types` fails when a
  configured page type is absent instead of leaving its unpinned fields
  unmasked with a warning. All three default to `false`, match the CLI flags of
  the same name, and are exposed in the SPA run form. Each job writes
  to `<out>/<job_id>/` and appends prefixed records to `<out>/manifest.jsonl`,
  so earlier runs and their masked PDFs are preserved. Jobs end as `done`,
  `verify-failed`, `needs-review` (some inputs errored), `cancelled` or `error`;
  the SPA treats all of these as terminal.

PII routes:

- `POST /api/pii` — `{config?, pdf, page, detector?, page_type?, language?,
  model?, min_confidence?, scan_source?}` runs the `pii` stage and returns
  candidates with `box_source`, `box_target` and `box_ref`. Omitted
  detector/language/model/threshold fall back to the config `pii` block.
  `scan_source` is `reference` or `target`: use `reference` when `pdf` is the
  config's reference page, so accepted fields fan out by page type instead of
  being pinned to the reference page number as a target page.
- `POST /api/pii/accept` — `{config?, candidates: [...]}` appends explicitly
  selected candidates to the named config and returns the new fields. It does
  not change the active config.
- `GET /api/pii/queue?out=DIR` — reads `pii_queue.jsonl` from `DIR` and returns
  the queued candidates. For API jobs, pass the job directory (`<out>/<job_id>`),
  which is where a run with `pii.scan_on_run: true` writes the queue.

The SPA PII tab uses these routes, including loading a run's queue;
candidates are never auto-accepted. The CLI `formmask stage` command runs the
same `formmask_pipeline.registry` stages locally.
