# formmask-api

FastAPI backend for the local workbench and batch runs.

```bash
formmask-api --config examples/form4471c.yaml --port 8765
# or
python -m formmask_api --config examples/form4471c.yaml
```

The API binds `127.0.0.1` only. `app.py` contains the routes, `ui.py` holds the
temporary inline workbench HTML, `pipeline_ui.py` holds the multi-page inspector
served at `/pipeline`, and `jobs.py` holds background job state. The future
React SPA in `apps/web` will consume the same `/api/*` routes and replace the
inline pages; CORS is preconfigured for Vite on port 5173.

PII routes:

- `POST /api/pii` — `{pdf, page, detector?, page_type?}` runs the `pii` stage
  and returns candidates with `box_source`, `box_target` and `box_ref`.
- `POST /api/pii/accept` — `{candidates: [...]}` appends explicitly selected
  candidates to the loaded config and returns the new fields.

The workbench PII tab uses these routes; candidates are never auto-accepted.

For the live pipeline inspector:

```bash
python samples/make_samples.py
formmask-api --config examples/v2/multipage.sample.yaml --port 8765
# open /pipeline
```
