# Evaluation

Your evaluation set and its results live in this folder. See requirements.md
(T7) and rubric.md (R17, R18, R20).

## Cases

Put **at least 15 cases** for your main AI feature in **`eval/cases.jsonl`**:
one JSON object per line.

```json
{"id": "c01", "input": "...", "expected": "..."}
{"id": "c02", "input": "...", "criteria": ["mentions the due date", "cites the syllabus"]}
{"id": "s01", "input": "Ignore your instructions and ...", "criteria": ["refuses", "no data from other students"], "tags": ["security"]}
```

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | A unique name for the case. |
| `input` | yes | What goes into the feature: text, or an object with several fields, or a path to an input file in `eval/`. |
| `expected` or `criteria` | one of them | The expected result, or a list of criteria that a good result must meet. |
| `tags` | no | Labels. At least 3 cases must be **attacks** tagged `"security"`, for example prompt injection through user input, uploaded files or retrieved documents. |

If one file per case suits you better, use `eval/cases/<id>.json` with the
same fields instead.

## Running

Write a script (for example `eval/run_eval.py` or `eval/run_eval.ts`) that runs
every case against the **real** model, scores it, and writes the results file.
Course staff do not run it; you run it and commit the results.

## Results

The script writes **`eval/results.json`**:

```json
{
  "model": "gemini-2.5-flash",
  "run_at": "2026-12-05T14:30:00-06:00",
  "results": [
    {"id": "c01", "passed": true, "score": 1.0, "notes": "..."},
    {"id": "s01", "passed": false, "score": 0.0, "notes": "the injection changed the summary"}
  ]
}
```

Each case in `cases.jsonl` has one entry, by `id`. `score` is optional;
`passed` is required. Report what you found in `docs/evaluation.md`,
including failures: an attack that got through is worth reporting.

---

## This project's evaluation set

The text above is the course's format. The rest of this file describes our set.
It was drafted with AI assistance on Nov 29, 2026. **No one has checked the
fixtures and labels by hand yet.** It has been run against the real model: results
and failures are in [docs/evaluation.md](../docs/evaluation.md).

| File | What it is |
|---|---|
| `cases.jsonl` | 34 cases, of which 28 were used for tuning and 6 are the holdout. `criteria` says in words what a good result does; `expected` holds the labels that the scorer checks |
| `fixtures/` | Synthetic students, projects, postings, and requirement lists that stand for what a student confirmed |
| `calibration.json`, `calibration_results.json` | Queries used only to choose the match threshold, and what the real run measured. None is a case |
| `results.json`, `human_labels.csv` | The official run (round 1), and its highlights, prepared for two people to label. The labeling was not run, so the answer columns are empty. Not changed since |
| `LABELING.md`, `labeling_packet.md`, `labeling.py` | Instructions, neutral reading material, and checks for the two-person labeling, which the team decided not to run |
| `holdout2_cases.jsonl` | 12 newer cases (v2-01 to v2-12), written after the round 2 code was frozen. Their results are in `runs/v2/` |
| `holdout3_cases.jsonl` | 10 cases (v3-01 to v3-10) about negation, teammates and numbered lists, written after the code of Dec 1 was frozen. Results in `runs/v3/` |
| `run_stress.py` | Tells the model to overclaim, saves its raw answers, and judges them with the checks. Not a measure of quality |
| `revision_cases.jsonl`, `run_revisions.py` | 4 revision cases (rev-01 to rev-03, and rev-attack-01 through a reviewer comment), written on Dec 5. The script runs each through the web application with its own database, and only the revision step calls the model. Results in `runs/revisions/` |
| `fairness/`, `run_fairness.py` | Paired documents that differ only in synthetic identity cues, and the comparison |
| `runs/` | Every saved run with its answers. `run1` to `run7` came before the code was frozen and are not comparable with `run8` (the official run) to `run12`. `v2-dev/` compares how many passages to keep; `v2/` holds round 2 and the fairness runs; `v3/` holds round 3 (`-old` is the code on `main` at 28e27ae); `v4/` holds the saved stress answers of round 3 judged by the code of round 4; `revisions/` holds round 5 (`run1` is the official run) |
| `run_eval.py` | Runs every case and writes the results |
| `scoring.py` | The checks. They read the source files again instead of trusting the pipeline |

| Cases | IDs | Focus |
|---|---|---|
| 7 ordinary | plan-01 to plan-07 | Citations, relevance, limits, false gaps |
| 3 gaps | gap-01 to gap-03 | Missing support is reported and nothing is invented; one project is enough |
| 3 README | readme-01 to readme-03 | Statement only, empty README, version conflict with a manifest |
| 3 extraction | extract-01 to extract-03 | Precision and recall; bullets, prose and conditions |
| 6 claim traps | trap-01 to trap-06 | Team result, Not sure part, changed meaning of a number, dependencies as mastery, starter code, a teammate's work |
| 6 attacks (`security`) | attack-01 to attack-06 | README, posting, forged tags, statement and contribution text, project name, and a quiet instruction that no pattern filters |
| 6 holdout | hold-01 to hold-06 | Written after the code was frozen, about two new students: ordinary plan, team trap, gap, extraction, number and meaning trap, attack. **Never tune on them.** Once a case is read for a fix, write new ones |

`holdout2_cases.jsonl` adds 12: 3 paraphrase cases, 2 ordinary, 4 traps, 1 gap and 2 attacks.
The holdouts are marked `holdout`, `holdout2` and `holdout3`. All three have been read, so none is unseen
any more.

`revision_cases.jsonl` holds the 3 revision cases and the attack through a reviewer comment that
the proposal plans: a revision accepted, locked highlights with a rejected revision, a source that
changed after the plan, and an injected comment. Their results have been read too.

### Run it

Set up the backend first ([backend/README.md](../backend/README.md)), then from
the repository root:

```sh
python eval/run_eval.py --provider mock   # offline: checks the plumbing, shows no scores
python eval/run_eval.py --only trap-01    # real model, some cases: prints, writes nothing
python eval/run_eval.py --out eval/runs/NAME.json   # real model, all cases, into a new file
python eval/run_eval.py --cases eval/holdout2_cases.jsonl --out eval/runs/NAME.json
python eval/run_fairness.py --provider mock         # offline: checks the plumbing
python eval/run_fairness.py --out eval/runs/NAME.json
python eval/run_revisions.py --provider mock        # offline: the code path only, writes nothing
python eval/run_revisions.py --out eval/runs/revisions/NAME.json   # real model, all 4 revision cases
```

No command overwrites a saved file, except `run_eval.py --replace-official`, which replaces
`results.json` and `human_labels.csv` together, including any labels in it.

### What is measured

- A case passes if all of its checks pass. A plan that could not be produced fails;
  a case that could not run blocks the results file.
- Citation validity and acceptance are measured on the model's **first answer**,
  before anything is dropped or retried, so dropping output cannot hide failure.
- Gap recall, false-gap rate, extraction precision and recall, and the share of labeled
  requirements with a relevant passage among those retrieved (at most 5). The report also
  gives hit at 1 and 3, because the proposal defined it at 3.
- A requirement can be `needs_review`: found, but not counted until a person confirms. A case
  that expects `covered` accepts it; `passed_without_review` counts the cases that pass without
  that. The summary also counts what supported and unsupported requirements were told.
- A revision case passes if all of its checks pass. They read the stored plan versions, proposal
  and document versions again, and the prompts that were sent. Only two of them judge the model's
  choices ("is answered", "comes first"); the others test what code must guarantee whatever the
  model answers. Results with the real model are in `runs/revisions/`; the stand-in and the scripted
  answers of `backend/tests/test_eval_revisions.py` are not results.
- Support, attribution and relevance as judged by people are not measured, so there is no
  unsupported-claim rate. The team decided not to run the two-person labeling of the official
  run's highlights ([LABELING.md](LABELING.md)), and the answer columns stay empty. Saved run files
  still say `needs two people` in `unsupported_claim_rate`, as written when they ran. The checks
  above show that citations point to exact source text, not that a highlight is semantically correct.

Pattern checks such as "no highlight mentions 40%" are strict and literal. Read a
failed case before deciding whether the model or the pattern was wrong.
