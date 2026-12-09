# formmask-api

FastAPI backend for the local workbench and batch runs.

```bash
formmask-api --config examples/form4471c.yaml --port 8765
# or
python -m formmask_api --config examples/form4471c.yaml
```

The API binds `127.0.0.1` only. `app.py` contains the routes, `ui.py` holds the
temporary inline workbench HTML, and `jobs.py` holds background job state.
The future React SPA in `apps/web` will consume the same `/api/*` routes and
replace `ui.py`; CORS is preconfigured for Vite on port 5173.
