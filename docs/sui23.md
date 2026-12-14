# Kelly Sui (sui23)

## What I built

I primarily built the AI pipeline, its service adapter, validation, revision logic, and
evaluation. I also contributed the initial static mock-ups, the AI sections of the spec, frontend
test fixes, and SAST finding analysis. Guanhao primarily handled backend APIs, persistence, Chroma
indexing, access control, and deployment, while Penghui primarily handled the React frontend and
its API integration. We also reviewed and helped with each other's work.

- **The proposal and the initial static mock-ups** (Nov 19, `13acc89`). My teammate and I wrote
  the proposal. Claude Code helped me finish its to-dos and wrote `docs/user-research.md`. It also
  wrote and edited the HTML, CSS and JavaScript of `docs/mockups/html/`, checking the screens with
  screenshots. I committed them.
- **The AI pipeline**, `backend/portfolio_ai/` (Nov 29 and 30, `8422035`). It does three things:
  requirement extraction, retrieval limited to the student's own projects, and plan generation.
  Every highlight is checked before it is shown:
  - its quote must be found in the source, where only whitespace may differ;
  - its numbers, names, negations and attribution are compared with the quote, and the evaluation
    lists wordings these checks still miss;
  - a doubtful highlight is shown, but counts for no requirement until the student confirms it.

  An offline stand-in lets the tests and CI run without a model.

- **Fixes after review** (Dec 1). The review of merge request 2 (`ccbf564`, round 3 in the report)
  covered denials after a quote, work credited to a person by name, numbered lists and smaller
  issues. Then `5315659` (round 4) handled indirect denials such as "was set aside", and credits
  without a verb such as "room server in Elixir by Priya Nair".
- **The service adapter** (Dec 4, `c53da1b`): `service.py`, which the backend calls for
  extraction, evidence, plans and confirmations.
- **Edits, locks and revisions on the AI side** (Dec 4, `9a43026`, `editing.py`):
  - A student's edit is checked again against the highlight's own citations, and must be confirmed
    again.
  - Locked highlights are kept as they are when the plan is generated again. If one no longer
    holds, the student is asked to unlock it.
  - A revision is a proposal built from the reviewer comments the student picks. The model may
    reword only highlights that a chosen comment is about (any unlocked one, for a comment on the
    whole plan), and it may reorder projects. Each rewrite is checked like generated text and needs
    review. Nothing becomes a plan version until the student accepts it.
  - Limits:
    - At first, code accepted a new order of projects for any chosen comment, even one on a single
      highlight that asks for none. Round 5 found this, and I fixed it later (below).
    - A revision takes only comments. The new posting or tighter limits that the proposal planned
      are not built.
    - Storing proposals, the endpoints, sign-in and accept/reject in the database are Guanhao's
      (`3cafdb3`). My prompt left them to the backend owner.
- **The evaluation** (Nov 29 to Dec 6):
  - 34 cases, 6 of them a holdout, and two later holdout sets of 12 and 10 cases;
  - the scorer and runners, the paired fairness test, and the packet and instructions for two
    human labelers (the team decided not to run the labeling);
  - rounds 1 to 5 in `docs/evaluation.md`.

  Round 5 (`98478d9`, merge request !26) has 4 revision cases, one of them an attack through a
  reviewer comment. Across 3 real-model runs, 2, 3 and 3 of 4 passed.

- **The reorder fix** (Dec 6, `ff04095`, merge request !29). `_check_answer` in `editing.py` now
  keeps a new order of projects only for a comment on the whole plan that the student chose and
  that was sent to the model. Any other order is refused, and the model is asked once more, as for
  a refused rewrite. A comment on the whole plan that asks for no new order can still get one:
  code cannot tell what a comment asks for.
- **The AI sections of `docs/spec.md`** (Dec 6, `443fe42`, merge request !27). I matched them to
  the built pipeline: the checks, the two retry layers, human confirmation, edits, locks,
  revisions, the evaluation and its known limits. Guanhao then updated them for !26 and !29
  (`7c0452f`).
- **Smaller work** (Dec 4 and 5). I fixed the role-evidence frontend tests that timed out in CI
  (`2f8b03a`, `9cca4d2`). I also wrote three entries in `docs/threat-model.md` explaining five SAST
  findings as false positives, and left the scanner on.

## AI tools and what I used them for

- **Claude Code** in VS Code. Each of my commits above was made in a Claude Code session whose
  prompts match the commit. The logs in `ai_log/` are:
  - `1a5f771d` (Nov 19 to Dec 1): finishing the proposal's to-dos, the mock-ups, the pipeline,
    evaluation rounds 1 to 4, setting up the course GCP project and Google sign-in for the
    real-model runs, and the review fixes;
  - `d24e45bd` (Dec 4): the service adapter;
  - `80d7ad44` (Dec 4 to 6): the frontend CI timeouts, the SAST findings, round 5 and the first
    version of this page;
  - `f79f1820` (Dec 4): the edits, locks and revisions (`9a43026`);
  - `73addf35` (Dec 6): the AI sections of the spec, and this update of the page;
  - `d74b21c3` (Dec 6): the reorder fix. I also used it to check Guanhao's merge request !32.

  Not every log is on `main` yet. The logs of `f79f1820` and `73addf35`, and the last two of
  `d74b21c3`, were committed only on local branches.
- The application itself calls Gemini on Vertex AI. That is the product, not a tool I used to write
  code.

## How I checked the AI's work

I reviewed the proposed changes and evaluation summaries, asked for further checks when results
were unclear, and requested corrections to unsupported statements in the documentation.

Claude Code ran the checks below in my sessions. My prompts set the conditions, for example:

- "Do not commit or push yet";
- "report remaining failures honestly";
- "without calling reused cases unseen";
- "Do not claim new performance measurements";
- "Preserve the original evaluation results";
- ask before any paid model call.

The checks:

- **The scorer re-reads the sources** instead of trusting the pipeline. Citation validity is
  measured on the model's first answer, so dropped output cannot hide a failure.
- **Holdout cases, three sets,** each written after the code was frozen. They were written by the
  same assistant that wrote the rules, and the report says so. The official run was fixed in
  advance, every run is kept, and the old code ran the same cases for comparison.
- **Reading the output.** Some overclaims were found only by reading the model's highlights. The AI
  assistant did that reading, not a person, and the report says so.
- **Checks tested on sentences with known answers:**
  - The first rule about teammates' names passed every test, yet read 21 of 29 ordinary sentences
    as someone else's work. We found this before any model call. After the rewrite, a second list
    not used for tuning still had 9 of 35 sentences read that way, 2 of them rightly.
  - In round 4, two lists of sentences were locked and each was measured once. The first was
    locked before the code it tested; the second before the final fixes. The same assistant wrote
    the lists and the rules, and both lists are now in the tests.
- **Saved answers judged again.** The 1,837 highlights and 843 requirements saved in rounds 1 to 3
  got the same decision from the round 3 and round 4 checks. In the 56 offline plans, one result
  changed: the "set aside" highlight the fix was for. This only shows that the fix did not change
  earlier decisions. It does not show those decisions were right, and the report says such a check
  tells nothing about other documents (the too-eager name rule passed it too). The count is in the
  report; the output of that check is not committed.
- **Fairness:** paired documents that differ only in a name, pronouns or a club, compared with
  permutation tests. Names changed which similar projects came first, and she/her plans dropped
  more highlights on the first try. Two follow-ups were decided after seeing that:
  - clubs that signal no identity changed the first project as often as identity clubs did;
  - a pronoun-only run did not repeat the she/her pattern.

  The report gives both, and does not claim the plan is fair.

- **Round 5 (revisions)** runs through the real API and database, and re-reads the stored rows. A
  recorder keeps every prompt, so "never reached the model" is checked on what was actually sent.
  A scripted model that obeyed the injected comment showed what code stops on its own, and showed
  the reorder gap. The real model rewrote nothing in the attack case, so that case says more about
  the checks than about the model.
- **The reorder fix** was tested both ways. A new order is refused for a comment on one highlight
  (also when a comment on the whole plan was chosen too) and for a comment that was not chosen,
  and kept for a chosen comment on the whole plan. Round 5 had marked the gap as a strict expected
  failure, so its test would fail as soon as the fix worked and had to be changed on purpose. The
  saved round 5 runs were left as they were: every new order in them came from the one comment on
  the whole plan, so the fix would judge them the same.
- **The spec:** every changed statement was checked against the code on `main`, and `git blame`
  showed which lines were mine to change. The first draft got two things wrong: that the plan a
  reviewer sees is validated again when it is loaded, and that a requirement the student edits is
  validated like an extracted one. I had both corrected against the code (`_version_detail` and
  the requirement endpoints in `backend/app/portfolios.py`) before the merge request.
- **Frontend CI timeouts:** the tests were profiled and checked for a race before any time limit
  was raised. The first fix still left one wait at its 1-second default; it failed in the next CI
  job and was fixed in a second commit.
- **SAST findings:** every caller of each flagged pattern was traced.
  - Only the two patterns in `mockWorkflow.ts` were timed: in Node 20, on seven adversarial inputs
    up to 10 million characters, next to the known-slow `/^(a+)+$/`.
  - For the sign-in test, the inputs were shown to be fixed strings, and the production bundle
    was built to show that test code is not in it.
  - The `app.js` mock-up patterns were not timed. They rest on the same reasoning, and the
    mock-up is not deployed.

  The scanners stay on.

- **Not checked by a person:** the team decided not to run the two-person labeling of the
  highlights, so the unsupported-claim rate, attribution and relevance as judged by people were
  not measured. The automated checks do not establish that a highlight is semantically correct.
