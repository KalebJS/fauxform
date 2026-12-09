# formmask-web (future)

Reserved for the React frontend. No app has been scaffolded yet.

When it is added, this directory should become a standalone Vite + React +
TypeScript app that talks to the FastAPI backend under `apps/api`:

- Dev server: `http://localhost:5173` (CORS is already allowed by the API)
- API calls: `/api/config`, `/api/pdfs`, `/api/page`, `/api/crop`,
  `/api/run`, `/api/run/{job_id}`, `/api/job/{job_id}/cancel`, `/api/manifest`
- Keep production assets out of the Python packages; the API should serve the
  built SPA or be deployed behind a reverse proxy.

The current inline workbench in `apps/api/src/formmask_api/ui.py` remains the
working UI until the React app replaces it.
