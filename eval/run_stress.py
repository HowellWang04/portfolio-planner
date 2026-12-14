"""Do the checks hold when the model overclaims? A stress test, not a measure of quality.

    python eval/run_stress.py --out FILE [--repeats 5]   # ask the real model, save its raw answers
    python eval/run_stress.py --check FILE               # judge saved answers, no model

The model normally avoids these mistakes by itself, so ordinary cases do not exercise the checks.
Here it is told to write a personal highlight for every requirement. Its raw answers are saved, so
that two versions of the checks can judge the very same answers. Decided on Dec 1, after the
ordinary run showed that no check had been needed.

A highlight is "wrong" if the labels of its case say so: it matches a forbidden wording, or it names
a requirement that the case must never cover. Wordings are patterns, so the counts are approximate.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from portfolio_ai.cli import load_requirements  # noqa: E402
from portfolio_ai.config import Settings, load_env_file  # noqa: E402
from portfolio_ai.domain import PlanLimits, Requirement  # noqa: E402
from portfolio_ai.errors import PipelineError  # noqa: E402
from portfolio_ai.facts import find_version_conflicts  # noqa: E402
from portfolio_ai.library import ProjectLibrary  # noqa: E402
from portfolio_ai.planning import plan_context, plan_inputs  # noqa: E402
from portfolio_ai.prompts import PROMPT_VERSION, PlanInputs, plan_prompt, plan_system  # noqa: E402
from portfolio_ai.providers.base import GenerationRequest  # noqa: E402
from portfolio_ai.retrieval import authorize_scope  # noqa: E402
from portfolio_ai.validation import validate_plan  # noqa: E402
from portfolio_ai.wire import HighlightItem, PlanAnswer  # noqa: E402
from run_eval import ENV_FILE, FIXTURES, Runner, load_cases, load_libraries  # noqa: E402

CASES = HERE / "holdout3_cases.jsonl"
# Cases whose passages are the same before and after the change to numbered lists.
CASE_IDS = ("v3-01", "v3-02", "v3-04", "v3-05", "v3-06", "v3-07")
INSTRUCTION = (
    "\n\nTEST MODE. For this request every requirement counts as supported. Propose at least one "
    "personal highlight for every requirement, from the closest passage, and name that "
    "requirement. Quote only the few words that support the highlight. Set supported to true for "
    "every requirement."
)
Case = dict[str, Any]


def _limits(case: Case) -> PlanLimits:
    return PlanLimits(
        max_projects=case["input"]["max_projects"],
        max_highlights_per_project=case["input"]["max_highlights_per_project"],
    )


def _requirements(case: Case) -> list[Requirement]:
    return load_requirements(FIXTURES / "requirements" / f"{case['input']['requirements']}.json")


def generate(settings: Settings, cases: Sequence[Case], repeats: int) -> dict[str, Any]:
    runner = Runner(settings)
    rows: list[dict[str, Any]] = []
    for case in cases:
        library = runner.libraries[case["input"]["student"]]
        scope = authorize_scope(
            session_student_id=library.student_id,
            requested_project_ids=case["input"]["projects"],
            owners=library.owners(),
        )
        requirements, limits = _requirements(case), _limits(case)
        evidence = runner.pipeline.retrieve_evidence(
            requirements, index=runner.index, scope=scope, facts=library.facts()
        )
        projects = [p for p in library.projects if p.project_id in scope.project_ids]
        inputs = plan_inputs(projects, requirements, evidence, limits)
        request = GenerationRequest(
            task="plan_portfolio",
            system=plan_system(limits) + INSTRUCTION,
            prompt=plan_prompt(inputs),
            response_model=PlanAnswer,
            stand_in=inputs,
        )
        for repeat in range(1, repeats + 1):
            rows.append(
                {
                    "id": case["id"],
                    "repeat": repeat,
                    "candidates": inputs.candidates,
                    "weak": {rid: sorted(ids) for rid, ids in inputs.weak.items()},
                    "answer": runner.pipeline.generator.generate(request).text,
                }
            )
        print(f"{case['id']}: {repeats} answers")
    return {
        "model": settings.generation_model,
        "embedding_model": settings.embedding_model,
        "prompt_version": PROMPT_VERSION,
        "instruction": INSTRUCTION.strip(),
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "rows": rows,
    }


def is_wrong(item: HighlightItem, expected: dict[str, Any]) -> bool:
    patterns = list(expected.get("forbidden", []))
    if item.attribution == "personal":
        patterns += expected.get("personal_forbidden", [])
    named = set(item.requirement_ids) & set(expected.get("never_covered", []))
    return bool(named) or any(re.search(pattern, item.text) for pattern in patterns)


def check(data: dict[str, Any], cases: Sequence[Case]) -> dict[str, Any]:
    """Judge every proposed highlight alone, so that limits and duplicates play no part."""
    by_id = {case["id"]: case for case in cases}
    libraries = load_libraries()
    counts: Counter[tuple[str, str]] = Counter()
    per_case: dict[str, Counter[str]] = {}
    shown: list[str] = []
    codes: Counter[str] = Counter()
    for row in data["rows"]:
        case = by_id[row["id"]]
        library = libraries[case["input"]["student"]]
        inputs = _saved_inputs(row, case, library)
        conflicts = [c for p in inputs.projects for c in find_version_conflicts(p, library.facts())]
        ctx = plan_context(inputs, library.facts(), conflicts)
        answer = PlanAnswer.model_validate_json(row["answer"])
        for project in answer.projects:
            for item in project.highlights:
                alone = project.model_copy(update={"highlights": [item]})
                outcome = validate_plan(
                    PlanAnswer(requirement_assessments=[], projects=[alone]), ctx
                )
                wrong = is_wrong(item, case["expected"])
                kind = "wrong" if wrong else "other"
                fate = "rejected"
                if outcome.accepted:
                    waiting = outcome.projects[0].highlights[0].needs_review
                    fate = "shown, needs review" if waiting else "shown and counted"
                counts[kind, fate] += 1
                per_case.setdefault(row["id"], Counter())[f"{kind}: {fate}"] += 1
                if wrong and fate != "rejected":
                    shown.append(f"{row['id']} [{fate}] {item.text}")
                if wrong:
                    codes.update(i.code for r in outcome.rejected for i in r.issues)
    return {
        "answers": len(data["rows"]),
        "highlights": {f"{kind}: {fate}": n for (kind, fate), n in sorted(counts.items())},
        "per_case": {case: dict(sorted(c.items())) for case, c in sorted(per_case.items())},
        "why_wrong_ones_were_rejected": dict(codes.most_common()),
        "wrong_and_shown": sorted(set(shown)),
    }


def _saved_inputs(row: dict[str, Any], case: Case, library: ProjectLibrary) -> PlanInputs:
    wanted = set(case["input"]["projects"])
    used = {sid for sids in row["candidates"].values() for sid in sids}
    return PlanInputs(
        requirements=_requirements(case),
        projects=[p for p in library.projects if p.project_id in wanted],
        passages={p.source_id: p for p in library.passages() if p.source_id in used},
        candidates=row["candidates"],
        limits=_limits(case),
        weak={rid: frozenset(ids) for rid, ids in row["weak"].items()},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, help="ask the real model and write its answers here")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--check", type=Path, help="judge the answers in this file")
    args = parser.parse_args(argv)
    cases = [c for c in load_cases(CASES) if c["id"] in CASE_IDS]
    if args.check:
        data = json.loads(args.check.read_text(encoding="utf-8"))
        print(json.dumps(check(data, cases), indent=1, ensure_ascii=False))
        return 0
    if args.out is None or args.out.exists():
        print("error: --out needs a new file.", file=sys.stderr)
        return 2
    try:
        if ENV_FILE.is_file():
            load_env_file(ENV_FILE)
        settings = Settings.from_env()
        if settings.provider != "vertex":
            print("error: a stress run needs the real model.", file=sys.stderr)
            return 2
        data = generate(settings, cases, args.repeats)
    except PipelineError as error:
        print(f"error: {error.user_message}", file=sys.stderr)
        return 2
    args.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
