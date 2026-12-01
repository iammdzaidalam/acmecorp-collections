# AcmeCorp Accounts: front end

React + Vite + TypeScript SPA. It talks to the back end over REST and holds no secret.

```bash
cp .env.example .env   # optional; the default is http://localhost:8000/api/v1
npm install
npm run dev            # http://localhost:5173
```

| Script | What it does |
|---|---|
| `npm run dev` | Dev server on port 5173 |
| `npm run build` | `tsc` (strict) then a production build into `dist/` |
| `npm run lint` | oxlint |
| `npm test` | vitest (money and date formatting) |

Layout: `src/api` (types and the one fetch client), `src/lib` (formatting), `src/components` (presentational), `src/pages` (one file per page).
