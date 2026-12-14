# Penghui Chen (pchen425)

I own the React frontend: all four screens, the demo data they run on locally, and the code that
calls the backend. I also wrote the review endpoints (`backend/app/reviews.py`) and made the demo
video. The AI pipeline
and the evaluation are Kelly's; the rest of the backend, the database and the deployment are
Guanhao's.

## What I built

| Merge request | What it added |
|---|---|
| !3 | The React app (Vite, React, TypeScript) and screen 1, the project library. One `Api` interface with two implementations: demo data in the browser (mock mode) and the backend (http mode). The frontend CI jobs (`tsc -b`, oxlint, Vitest), and the first draft of the API table in the spec |
| !5 | Screens 2 to 4: role and evidence, the portfolio plan, and review and revisions. Their demo requirements, evidence and plan are exported from the pipeline's output for the `riley` fixtures. The mock can make a model call time out or return bad output, to show the error states. Also the spec's API rows for portfolios, plans and reviews, which Guanhao later built the endpoints from |
| !12 | Signing in and out through the backend in http mode, and going back to the sign-in page, keeping the address, when the session ends |
| !18 | A fix for a sign-in test that failed once on a busy CI runner |
| !19 | A form to list the parts of a team project. Without it, in http mode no part could be marked Mine, so a team project never reached the plan |
| !20 | The review endpoints, with 28 tests: the list of reviewers, asking a reviewer, reading a review, a reviewer's list, comments and the review status. The MR also had notes for Guanhao on the five revision endpoints, which he built in !22 |
| !23 | The deployed frontend built in http mode, so every screen uses the backend |
| !24 | Clearer messages when the backend or the AI service is down, from the failure check below |
| !36 | The demo video, `docs/video/demo.mp4`: 2:28 of recordings of the deployed site with the real model, with captions and no sound. Before recording, I added Riley's demo projects to the deployed site through the API, from `eval/fixtures/libraries/riley/` |

I also reviewed and approved Kelly's !2, !4, !7 and !9 (the AI pipeline and its fixes, the
threat model, and the edit checks, locks and revisions in the pipeline) and Guanhao's !10, !11,
!13 to !17 and !22. In the spec I wrote the frontend row, the screens section and the first drafts of the
API rows.

## AI sessions

All my work was done with Claude Code (Claude Opus 5.5), in one session, `f34b26fd`, from Nov 30
to Dec 8. It was continued each time its context filled up, so it has many log files in
`ai_log/`, all ending in `_f34b26fd.md`. Each commit names the model. The same session also has
a few course exercises that are not part of this project (Dec 1 and Dec 4).

- **Nov 30 to Dec 3:** the app shell and screen 1 (!3), then screens 2 to 4 on demo data (!5),
  and the fixes after Kelly tried them. On Nov 30, a review of Kelly's pipeline (!2) with
  Claude Code's `code-review` skill.
- **Dec 4 and 5:** sign-in (!12), checking and merging Guanhao's backend MRs, the team parts
  form (!19), the review endpoints (!20) and the switch to http mode (!23). On the evening of
  Dec 5, the failure check and its fixes (!24).
- **Dec 6 and 7:** checking the deployed site, this document and my parts of the spec.
- **Dec 8:** the demo video (!36). I recorded the screens. Claude wrote the scripts that added the
  demo data, cut the recordings with ffmpeg and drew the captions and slides as images in headless
  Chrome, and it checked the frames with me.

The AI wrote most of the code and proposed most of the design, and I chose among its proposals
and asked about them first. For example: building all four screens on demo data first, so the
frontend did not wait for the backend, and writing the API draft into the spec so the backend
could be built to the same shapes; taking the review endpoints from the backend's list and
writing them myself, with notes in the MR for the revision endpoints Guanhao wrote next;
switching the deployed site to http mode myself, since I had left that step in the CI file;
running a failure check before the feature freeze; and, for the video, captions instead of a
voiceover, and close-ups where the app's own text was too small to read.

## How I checked the AI's work

- **Checks on every change.** `npm run typecheck`, `npm run lint` and `npm test` before each
  commit, and again in CI. The frontend tests grew from 29 at !3 to 70 at !24. They run against
  the demo data, so they need no backend or model. For `reviews.py`: `pytest`, `ruff` and `mypy`
  in strict mode.
- **Demo data from the real pipeline.** The mock's requirements, evidence and plan are the
  pipeline's own output, and the frontend types use the field names and values of
  `backend/portfolio_ai/domain.py`. So the screens were built against the real shapes, not ones
  the AI made up.
- **The screens against the real backend.** I ran the whole stack locally in Docker Compose with
  the offline model and the frontend in http mode, and had scripts drive the screens in headless
  Chrome, logging every `/api` call and page error. I did this for sign-in (12 of 12 checks, !12),
  the team parts (!19), the review endpoints (!20), and both roles through the whole workflow
  before I merged !22: edit a highlight, lock one, propose a revision (the locked highlight stayed
  as it was), accept it, then propose and reject another.
- **A failure check (Dec 5).** Before switching the deployed site to the backend, I broke things
  on purpose and looked at what each screen said:

  | Failure | What the screens showed | Result |
  |---|---|---|
  | Model timeout, too many requests, an answer that does not fit | The backend's sentence; the plan and requirements unchanged | Already right |
  | AI service not set up (503), no network, an edit with a number not in the source, session expired, Chroma stopped | A clear sentence for each; an expired session goes back to sign-in and then to the same page | Already right |
  | Backend stopped | "The server answered 502." | Fixed: "The server is not responding right now…" |
  | Backend stops while a page is open | An action took 60 seconds to fail | Fixed: 5 seconds |
  | AI service down, role and evidence | The same sentence twice, and "Retrieving passages" that never ended | Fixed |

  With the fixes taken out, the 4 tests written for them fail.
- **The deployed site (Dec 6).** The JavaScript file the site serves has the same name, which
  includes a hash of its content, as a local build of `main` in http mode, and not as a mock
  build. So the deployed site runs the http build with the fixes above.
- **A walk-through on the deployed site (Dec 8).** Recording the video was the first full run
  there with the real model. Riley signed in, added a project and two files, turned a posting
  into 8 requirements and confirmed them, generated a plan, had an edit with a made-up number
  refused, locked a highlight and asked Morgan to review. Morgan was refused Riley's library,
  commented and marked "Needs changes". Riley accepted a revision as version 4. After each part I
  read the plan, its versions and the review back from the API, to check that the video shows
  what was saved.
- **The video (Dec 8).** The frames around every cut were checked at 2 to 6 frames a second.
  Chrome's autofill (which showed a real email address), the macOS file dialog (which showed local
  folder names) and the last frames with password dots were cut. The sign-in is a still frame
  taken before the password was typed. Before each push the session logs were scanned for the
  demo passwords, secret-like values and my email address. My teammates had Claude review each
  cut; their notes changed several captions and scenes, for example a caption about Kubernetes that
  the screen seemed to contradict, and caught one wrong number (below).
- **Reviews of teammates' work.** For !2 the `code-review` skill reported about ten problems in the
  pipeline. Before I sent them to Kelly, three were reproduced by running her code (for example,
  a quote followed by "was never done" still passed the check). Kelly followed up in !4. For !9 I ran the backend and frontend tests on her branch. For !10 I ran
  the Compose stack and tried sign-in and the upload limit. For !13 to !17 I ran the backend tests
  and checked that no frontend code changed, but I did not read !15 to !17 line by line.
- **Mistakes I caught.**
  - The first version of screens 2 to 4 passed its tests, but when Kelly used it she found three
    problems: a new account had no way to start a portfolio, regenerating dropped locked
    highlights, and a requirement was shown as covered by a highlight the new plan no longer had.
    I had them fixed, with tests (!5).
  - The team parts gap (!19) had no failing test: the demo data had the parts built in. It
    showed only when I used the library against the real backend.
  - The AI's first `reviews.py` used a type and a method that the pipeline does not have; mypy and
    the tests caught both before the commit.
  - The AI's first failure script reported before the action had finished, so it missed the
    60-second wait. I found it only after the script waited for the message.
  - The deployed site is plain http, so the browser drops a session cookie marked `Secure`.
    Browsers treat localhost as secure, so no local test could show this. I wrote it into !23 and
    the spec: the VM needs `SESSION_COOKIE_SECURE=false`.
  - On camera, the first upload for campus Bike Rack Map picked the repository's own `README.md`
    and `docker-compose.yml`, so its code facts named mysql and chroma. The frames showed it. I
    uploaded the right files as version 2, and the video ends that scene before the facts appear.
  - When the AI shortened the slide on how we check the AI, it kept "0 of 45 attack runs" but
    dropped the 12 new cases, so the line said "34 cases × 5 runs", which has only 35 attack runs.
    A teammate's review caught it, and the merged video says 46 cases (`docs/evaluation.md`).

## Not verified

- The screens were checked only in Chrome on a desktop window, not in other browsers, on a phone
  or with a screen reader.
- On the deployed site, the walk-through used Riley and Morgan with one posting. Jordan's account
  and other postings were not tried there.
- The video's frames were checked around the cuts at 2 to 6 frames a second, not one by one.
