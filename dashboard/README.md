# Dashboard

Shows the claims manager which claims have gone quiet and why. All statuses come from the stale engine through the API. Nothing here applies a business rule.

Set up the backend first, as described in `CLAUDE.md`. Then load the demo data and start the API from `backend/`:

```powershell
.venv\Scripts\python -m claims.data load
.venv\Scripts\python -m uvicorn claims.api.app:app
```

Start the dashboard from `dashboard/` and open http://localhost:3000:

```powershell
npm install
npm run dev
```

Set `API_URL` if the API isn't at `http://127.0.0.1:8000`.

`lib/types.ts` mirrors `backend/claims/api/schemas.py`. Change both together.

The role switcher is for the demo and is not access control. The pilot needs real sign-in.
