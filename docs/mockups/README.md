# Portfolio Planner mock-up

A static, clickable HTML mock-up of the four main screens. It is a design
artifact for the proposal (T2) and is separate from the real React
frontend. All data is fictional: a demo student named Riley, five sample
projects, one job posting for a fictional company and a demo reviewer named
Morgan. The page makes no network, backend or model calls.

## Open it

Open [html/index.html](html/index.html) from a local checkout in any
modern browser. No install, build, account or credentials are needed.
GitLab shows the HTML source instead of rendering it.

Or serve it locally from the repository root:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs/mockups/html
```

Then visit `http://127.0.0.1:8000/`. Stop the server with Ctrl+C.

| Screen | Link | What you can do |
|---|---|---|
| 1. Project library | [#projects](html/index.html#projects) | Pick a project; add a file and watch it get indexed; read the file list, README checklist and code-observed facts; mark your part of a team project Mine, Shared or Not sure; edit the statement for the project with no README |
| 2. Role and evidence | [#evidence](html/index.html#evidence) | Edit the posting and limits; extract requirements again; confirm, edit, add or mark requirements not applicable; read up to three cited passages per requirement; see the gap message for R6 |
| 3. Portfolio plan | [#plan](html/index.html#plan) | Read the ranked projects, each highlight beside its source passage; open the dropped highlights; edit and lock highlights; regenerate; assign a reviewer; try the failure scenarios |
| 4. Review and revisions | [#review](html/index.html#review) | As student: pick comments, propose a revision, compare before and after, accept or reject, see versions. As reviewer: comment on highlights and set a status |

Use **Preview as** in the top bar to switch between the student and the
reviewer. `index.html?as=reviewer#review` opens the reviewer view directly.

## Suggested walkthrough

1. **Project library.** Course Planner API is a team project with every
   README section and its parts already marked. Dorm Energy Dashboard has
   no marked parts. Mark one as Mine and note that the plan's reason for
   excluding it changes. Study Group Bot has no README, so it shows the
   statement form.
2. **Role and evidence.** Select R6 (Kubernetes) to see the gap message.
   Press **Extract requirements** to simulate a fresh extraction. Every
   requirement then needs a check, and **Generate portfolio plan** stays
   disabled until each is confirmed or marked not applicable.
3. **Portfolio plan.** The first highlight is locked. Edit another one:
   - adding a number that is not in the cited passage fails the check;
   - personal wording on a team source ("I designed…") is flagged;
   - any other edit is marked "Needs your review".
   Open **Prototype scenarios**, choose a timeout or invalid output, then
   regenerate. The error keeps the current version.
4. **Review and revisions.** Two of Morgan's comments are ticked. Propose a
   revision: Raft Key-Value Store moves first and one highlight is
   reworded. If you locked that highlight first, the proposal leaves it
   alone. Accept to save a new version, or reject to keep the current one.
   Tick **Also lower the limit to 2** to see an unlocked highlight dropped.
5. Switch to **Reviewer**. Steps 1 to 3 are closed to the reviewer. Leave a
   comment on a highlight and set the status, then switch back to see it
   on the student side.

**Reset the example** at the bottom of the left rail restores the starting
state.

## What is simulated

- Extraction, retrieval, generation and revision all return fixed sample
  output after a short delay. Editing the posting or a requirement does not
  change the passages; the screen says so.
- Edit checks run in the browser: a number check against the cited
  passage and a simple wording flag for team sources. The real checks run
  on the server, and neither one can prove meaning.
- Revisions only have preset changes for Morgan's three sample comments.
  New comments are accepted but produce no change.
- Roles are a preview switch, not sign-in or access control. The real
  backend enforces who can see what on every request.
- Uploads add a placeholder file; nothing is read. GitHub import and
  Markdown export are shown disabled as should-have extensions.
- Changes are kept in this browser's local storage when allowed. Nothing is
  shared between devices.

## Files

- `html/index.html`: page shell, top bar and highlight editor dialog.
- `html/styles.css`: layout, components and narrow-screen rules.
- `html/app.js`: fictional data, routing and interactions.

System fonts only; no remote fonts, images, libraries or trackers.

## Checks performed

- `node --check` on `app.js`.
- A scripted click-through in headless Chrome drove the mock-up through 42
  checks. All passed. They covered:
  - every route and the reviewer block on steps 1 to 3;
  - contribution marks and simulated indexing;
  - requirement extraction, confirmation, editing and adding;
  - generation, the timeout and invalid-output errors, and regeneration
    keeping locks;
  - the three edit-check outcomes;
  - revision proposals with locks, reordering and the tighter limit;
    accepting and rejecting;
  - reviewer comments, including HTML escaping, and status;
  - reassigning the reviewer, reloading the page and resetting the example.
- Screenshots of all four screens were checked at desktop width, and at
  390 px in an iframe, which showed no horizontal page scrolling.
- Not checked: screen readers, browsers other than Chrome, and real users.
  The walkthrough with a potential user is planned in
  [../user-research.md](../user-research.md).
