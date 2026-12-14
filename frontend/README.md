# Portfolio Planner frontend

React 19, TypeScript and Vite. It follows the proposal mock-up in
[docs/mockups/](../docs/mockups/README.md) and reuses its stylesheet.

## Run it

Needs Node 20.

```sh
cd frontend
npm install
npm run dev          # http://localhost:5173
```

By default the app runs in **mock mode**: demo data for a fictional student
(Riley) and reviewer (Morgan) lives in the browser, and nothing is sent to a
server or a model. Use **Preview as** in the top bar to switch roles and
**Reset the demo data** in the sidebar to start over.

A walk through the four screens in mock mode:

1. **Project library**: mark Riley's parts of the team projects.
2. **Role and evidence**: extract requirements from the demo posting (all come
   back unconfirmed), confirm or mark each one, read the passages behind it,
   then **Generate portfolio plan**.
3. **Portfolio plan**: confirm H1 after reading its source, edit or lock a
   highlight, regenerate, and send the plan to Morgan.
4. **Review and revisions**: as Morgan, comment and set a status; as Riley,
   pick comments, propose a revision, and accept or reject it.

**Start without a portfolio** in the sidebar shows what a new student sees:
Riley's projects stay, but there is no posting or plan yet, and screen 2
starts with an empty posting form.

Model calls in mock mode wait about a second. To see how a screen handles a
model failure, open **Demo: what the model does next** on the plan screen and
pick a timeout or an answer in the wrong format; it applies to the next model
call (extract, generate or propose).

To use the FastAPI backend instead, start it on port 8000 and run:

```sh
VITE_API_MODE=http npm run dev
```

Vite forwards `/api` to `http://127.0.0.1:8000`. In this mode the app opens on a
sign-in page (`src/pages/SignIn.tsx`) and uses the backend's demo accounts and
`DEMO_PASSWORD`; the top bar has Sign out. A call that answers 401 later, when
the session has ended, brings the sign-in page back
(`src/api/sessionEvents.ts`). The backend has an endpoint for every call in
`src/api/http.ts`.

## Check it

```sh
npm run typecheck    # tsc -b
npm run lint         # oxlint, warnings fail
npm test             # vitest with jsdom, against the mock API
npm run build        # production build in dist/
```

CI runs the first three (`typescript-typecheck` and `frontend-tests` in
[.gitlab-ci.yml](../.gitlab-ci.yml)).

## Where things are

| Path | What it holds |
|---|---|
| `src/api/types.ts` | The JSON shapes from the backend. Names and enum values follow `backend/portfolio_ai/domain.py` |
| `src/api/client.ts` | The `Api` interface every screen calls, and the switch between mock and http |
| `src/api/http.ts` | The real calls. Paths match the API table in [docs/spec.md](../docs/spec.md#api) |
| `src/api/mock.ts`, `src/api/demoData.ts` | Mock mode for the project library: in-memory demo data that answers like the backend, errors included |
| `src/api/mockWorkflow.ts` | Mock mode for portfolios, plans and reviews: plan versions, edit checks, locks, revisions, model failures |
| `src/api/demo/pipelineData.ts` | Posting, requirements, evidence and plan exported from the AI pipeline's output for the `riley` fixtures. Generated: do not edit by hand |
| `src/pages/` | One component per screen, each with a `.test.tsx` beside it |
| `src/components/` | Layout (sidebar, top bar), chips, toast, the student-only gate, highlight card, coverage strip, source slip |
| `src/test/render.tsx` | `renderAt(path)` and card helpers for the page tests |
| `src/upload.ts` | What the browser checks before an upload. The backend must check again |

A new endpoint goes in three places: the `Api` interface, `http.ts` and
`mock.ts`, plus a row in the spec's API table.
