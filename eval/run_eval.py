"""Run the evaluation set against the real model and write eval/results.json.

    python eval/run_eval.py --out FILE           # every case, on Vertex AI, into a new file
    python eval/run_eval.py --cases FILE --out FILE   # another case file, such as a holdout
    python eval/run_eval.py --only trap-01       # some cases; prints, writes nothing
    python eval/run_eval.py --calibrate          # measure the match threshold (embeddings only)
    python eval/run_eval.py --rescore FILE       # score saved plans with today's checks, no model
    python eval/run_eval.py --provider mock      # check the plumbing; never writes results
    python eval/run_eval.py --replace-official   # write results.json and human_labels.csv again

Results are written only for a complete run with a real model, so the file can never hold
offline or partial output. An existing file is never overwritten, except by --replace-official.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from portfolio_ai.cli import load_requirements  # noqa: E402
from portfolio_ai.config import Settings, load_env_file  # noqa: E402
from portfolio_ai.domain import (  # noqa: E402
    ExtractionResult,
    PlanLimits,
    PortfolioPlan,
    Requirement,
    RunInfo,
)
from portfolio_ai.errors import (  # noqa: E402
    ConfigError,
    ModelUnavailableError,
    PipelineError,
)
from portfolio_ai.library import ProjectLibrary, load_library  # noqa: E402
from portfolio_ai.pipeline import PortfolioPipeline  # noqa: E402
from portfolio_ai.prompts import PROMPT_VERSION  # noqa: E402
from portfolio_ai.providers import CachedEmbedder, build_embedder, build_generator  # noqa: E402
from portfolio_ai.retrieval import (  # noqa: E402
    InMemoryPassageIndex,
    RetrievalScope,
    authorize_scope,
)
from scoring import (  # noqa: E402
    Check,
    check_extraction,
    check_plan,
    coverage_counts,
    gap_counts,
    labeled_passages,
    retrieval_hits,
)

FIXTURES = HERE / "fixtures"
CASES = HERE / "cases.jsonl"
ENV_FILE = HERE.parent / "backend" / ".env"
RESULTS = HERE / "results.json"
CALIBRATION_RESULTS = HERE / "calibration_results.json"
LABELS = HERE / "human_labels.csv"


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_libraries() -> dict[str, ProjectLibrary]:
    folders = sorted(p for p in (FIXTURES / "libraries").iterdir() if p.is_dir())
    return {library.student_id: library for library in map(load_library, folders)}


class Runner:
    """One index holds every student, so each case also tests that the scope keeps them apart."""

    def __init__(self, settings: Settings) -> None:
        self.pipeline = PortfolioPipeline(
            settings, build_generator(settings), CachedEmbedder(build_embedder(settings))
        )
        self.libraries = load_libraries()
        self.passages = [p for lib in self.libraries.values() for p in lib.passages()]
        self._index: InMemoryPassageIndex | None = None

    @property
    def index(self) -> InMemoryPassageIndex:
        if self._index is None:
            names = {p.project_id: p.name for lib in self.libraries.values() for p in lib.projects}
            self._index = self.pipeline.build_index(self.passages, names)
        return self._index

    def run(self, case: dict[str, Any]) -> dict[str, Any]:
        step = case["input"]["step"]
        try:
            return self._extract(case) if step == "extract" else self._plan(case)
        except ConfigError:
            raise
        except ModelUnavailableError as error:
            return {"id": case["id"], "passed": False, "not_run": True, "notes": error.user_message}
        except PipelineError as error:
            # No usable output is a failure, never a perfect score.
            problems = "; ".join(getattr(error, "problems", ())[:3])
            return {
                "id": case["id"],
                "passed": False,
                "score": 0.0,
                "generation_failed": True,
                "notes": f"{type(error).__name__}: {error.user_message} {problems}".strip(),
            }

    def _extract(self, case: dict[str, Any]) -> dict[str, Any]:
        posting = (FIXTURES / "postings" / f"{case['input']['posting']}.txt").read_text("utf-8")
        result = self.pipeline.extract_requirements(posting)
        checks, score = check_extraction(result, case["expected"], posting)
        return {
            **_scored(case, checks),
            "extraction": {
                "precision": round(score.precision, 3),
                "recall": round(score.recall, 3),
                "dropped": len(result.rejected),
            },
            "counts": vars(score),
            "model_version": result.run.model_version,
            "requirements": [r.model_dump(mode="json") for r in result.requirements],
        }

    def _plan(self, case: dict[str, Any]) -> dict[str, Any]:
        spec, expected = case["input"], case["expected"]
        library = self.libraries[spec["student"]]
        wanted = spec["projects"]
        project_ids = [p.project_id for p in library.projects] if wanted == "all" else wanted
        scope = authorize_scope(
            session_student_id=library.student_id,
            requested_project_ids=project_ids,
            owners={k: v for lib in self.libraries.values() for k, v in lib.owners().items()},
        )
        requirements = load_requirements(FIXTURES / "requirements" / f"{spec['requirements']}.json")
        facts = library.facts()
        evidence = self.pipeline.retrieve_evidence(
            requirements, index=self.index, scope=scope, facts=facts
        )
        hits, labeled = retrieval_hits(evidence, expected, self.passages)
        plan = self.pipeline.create_plan(
            library.projects,
            requirements,
            evidence,
            scope=scope,
            facts=facts,
            limits=PlanLimits(
                max_projects=spec["max_projects"],
                max_highlights_per_project=spec["max_highlights_per_project"],
            ),
        )
        checks = check_plan(plan, expected, library=library, project_ids=project_ids)
        return {
            **_scored(case, checks),
            "retrieval": {"hit_at_k": hits, "labeled": labeled},
            "gaps": gap_counts(plan, expected),
            "coverage": coverage_counts(plan, expected),
            "candidate": _candidate_counts(plan),
            "rejected_codes": dict(
                Counter(i.code for r in plan.rejected_highlights for i in r.issues)
            ),
            "model_version": plan.run.model_version,
            "plan": plan.model_dump(mode="json"),
        }


def _candidate_counts(plan: PortfolioPlan) -> dict[str, int]:
    first = plan.run.attempts[0] if plan.run.attempts else None
    return {
        "first_proposed": first.proposed if first else 0,
        "first_accepted": first.accepted if first else 0,
        "first_citations": first.proposed_citations if first else 0,
        "first_valid_citations": first.valid_citations if first else 0,
        "shown": len(plan.highlights),
        "calls": len(plan.run.attempts),
    }


def _scored(case: dict[str, Any], checks: list[Check]) -> dict[str, Any]:
    failed = [c for c in checks if not c.passed]
    return {
        "id": case["id"],
        "passed": not failed,
        # The older, stricter ruler: "covered" must mean covered without a person.
        "passed_without_review": not failed and not any(c.by_review for c in checks),
        "score": round(sum(c.passed for c in checks) / len(checks), 3),
        "notes": "; ".join(f"{c.name}: {c.note}" if c.note else c.name for c in failed)
        or f"all {len(checks)} checks passed",
    }


_COVERAGE_KEYS = {
    "labeled": "",
    "counted_as_covered": "_covered",
    "needs_review": "_needs_review",
    "reported_as_gap": "_gap",
}


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    def total(group: str, key: str) -> int:
        return sum(r.get(group, {}).get(key, 0) for r in results)

    def ratio(a: int, b: int) -> float | None:
        return round(a / b, 3) if b else None

    return {
        "cases": len(results),
        "passed": sum(r["passed"] for r in results),
        "passed_without_review": sum(r.get("passed_without_review", False) for r in results),
        "generation_failures": sum(bool(r.get("generation_failed")) for r in results),
        "not_run": sum(bool(r.get("not_run")) for r in results),
        # Measured on the model's first answer, before anything is dropped or retried.
        "citation_validity_first_answer": ratio(
            total("candidate", "first_valid_citations"), total("candidate", "first_citations")
        ),
        "highlights_accepted_first_answer": ratio(
            total("candidate", "first_accepted"), total("candidate", "first_proposed")
        ),
        "supported_requirements": {
            key: total("coverage", f"supported{suffix}") for key, suffix in _COVERAGE_KEYS.items()
        },
        "unsupported_requirements": {
            key: total("coverage", f"unsupported{suffix}") for key, suffix in _COVERAGE_KEYS.items()
        },
        "gap_recall": ratio(total("gaps", "found_gaps"), total("gaps", "labeled_gaps")),
        "false_gap_rate": ratio(total("gaps", "false_gaps"), total("gaps", "labeled_supported")),
        "retrieval_hit_at_k": ratio(total("retrieval", "hit_at_k"), total("retrieval", "labeled")),
        "extraction_precision": ratio(total("counts", "matched_items"), total("counts", "items")),
        "extraction_recall": ratio(total("counts", "matched_labels"), total("counts", "labels")),
        "unsupported_claim_rate": "needs two people: fill in human_labels.csv",
    }


# ---------------------------------------------------------------- threshold


def calibrate(settings: Settings) -> dict[str, Any]:
    """Compare scores of relevant passages with the best wrong match of unsupported queries."""
    runner = Runner(settings)
    data = json.loads((HERE / "calibration.json").read_text(encoding="utf-8"))
    queries = data["queries"]
    vectors = runner.pipeline.embedder.embed_queries([q["query"] for q in queries])
    positive: list[float] = []
    negative: list[float] = []
    rows: list[dict[str, Any]] = []
    for query, vector in zip(queries, vectors, strict=True):
        library = runner.libraries[query["student"]]
        scope = RetrievalScope(library.student_id, frozenset(library.owners()))
        ranked = runner.index.search(vector, scope, top_k=1000)
        relevant = set().union(
            *(labeled_passages(label, runner.passages) for label in query["relevant"])
        )
        if relevant:
            best = max(h.score for h in ranked if h.passage.source_id in relevant)
            rank = next(i for i, h in enumerate(ranked, 1) if h.passage.source_id in relevant)
            positive.append(best)
            rows.append({"query": query["query"], "supported": True, "score": best, "rank": rank})
        else:
            negative.append(ranked[0].score)
            rows.append({"query": query["query"], "supported": False, "score": ranked[0].score})
    threshold, balanced = best_threshold(positive, negative)
    return {
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "embedding_model": settings.embedding_model,
        "embedding_location": settings.embedding_location,
        "embedding_dimensions": settings.embedding_dimensions,
        "threshold": threshold,
        "balanced_accuracy": round(balanced, 3),
        "kept_supported": f"{sum(s >= threshold for s in positive)} of {len(positive)}",
        "rejected_unsupported": f"{sum(s < threshold for s in negative)} of {len(negative)}",
        "queries": rows,
    }


def print_calibration(data: dict[str, Any]) -> None:
    for row in data["queries"]:
        kind = "supported" if row["supported"] else "unsupported"
        rank = f"(rank {row['rank']})" if row["supported"] else ""
        print(f"  {kind:12} {row['score']:.3f} {rank:10} {row['query']}")
    print(
        f"Best threshold {data['threshold']:.3f}: keeps {data['kept_supported']} supported and "
        f"rejects {data['rejected_unsupported']} unsupported queries (balanced accuracy "
        f"{data['balanced_accuracy']:.2f})."
    )


def best_threshold(positive: list[float], negative: list[float]) -> tuple[float, float]:
    """Highest balanced accuracy; on a tie, the lower threshold, which hides less evidence.

    The result lies halfway to the next lower score, so that the weakest supported query does not
    sit exactly on the edge.
    """
    scores = sorted({*positive, *negative})
    best = (0.0, 0.0)
    for position, candidate in enumerate(scores):
        kept = sum(s >= candidate for s in positive) / len(positive)
        rejected = sum(s < candidate for s in negative) / len(negative)
        accuracy = (kept + rejected) / 2
        if accuracy > best[1]:
            below = scores[position - 1] if position else candidate
            best = (round((candidate + below) / 2, 3), accuracy)
    return best


# ---------------------------------------------------------------- output


def write_results(
    settings: Settings, results: list[dict[str, Any]], path: Path, *, real: bool
) -> None:
    if not real:
        raise ValueError("offline output is never written as results")
    versions = sorted({r["model_version"] for r in results if r.get("model_version")})
    data = {
        "model": settings.generation_model,
        "model_versions_served": versions,
        "embedding_model": settings.embedding_model,
        "prompt_version": PROMPT_VERSION,
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "settings": {
            "location": settings.google_cloud_location,
            "embedding_location": settings.embedding_location,
            "embedding_dimensions": settings.embedding_dimensions,
            "thinking_level": settings.thinking_level,
            "top_k": settings.retrieval_top_k,
            "always_keep": settings.retrieval_always_keep,
            "min_score": settings.retrieval_min_score,
            "min_score_source": settings.retrieval_min_score_source,
        },
        "summary": summarize(results),
        "results": results,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_label_sheet(results: list[dict[str, Any]], path: Path) -> None:
    """Accepted and dropped highlights, for two people to judge against the sources."""
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["case", "shown", "attribution", "highlight", "quotes", "dropped_because",
             "supported_yes_no", "attribution_ok_yes_no", "relevance_0_to_2", "labeler"]
        )  # fmt: skip
        for result in results:
            plan = result.get("plan")
            if not plan:
                continue
            for project in plan["projects"]:
                for h in project["highlights"]:
                    quotes = " | ".join(" ".join(c["quote"].split()) for c in h["citations"])
                    row = [result["id"], "yes", h["attribution"], h["text"], quotes, ""]
                    writer.writerow([*row, "", "", "", ""])
            for r in plan["rejected_highlights"]:
                codes = " ".join(i["code"] for i in r["issues"])
                writer.writerow([result["id"], "no", "", r["text"], "", codes, "", "", "", ""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=("vertex", "mock"))
    parser.add_argument("--only", default="", help="comma-separated case IDs")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--rescore", type=Path, help="a saved results file")
    parser.add_argument("--out", type=Path, help="write the run to this new file")
    parser.add_argument("--cases", type=Path, default=CASES, help="another file of cases")
    parser.add_argument(
        "--replace-official",
        action="store_true",
        help="overwrite results.json and human_labels.csv, including any labels in it",
    )
    args = parser.parse_args(argv)
    try:
        if ENV_FILE.is_file():
            load_env_file(ENV_FILE)
        if args.rescore:
            return rescore(args.rescore, args.cases)
        settings = Settings.from_env(provider=args.provider)
        if args.calibrate:
            data = calibrate(settings)
            print_calibration(data)
            if settings.provider == "mock":
                print("OFFLINE STAND-IN: these numbers say nothing about a real embedding model.")
            else:
                text = json.dumps(data, indent=2) + "\n"
                target = args.out or CALIBRATION_RESULTS
                if target.exists():
                    print(f"{target.name} exists, so nothing was written. Use --out.")
                else:
                    target.write_text(text, encoding="utf-8")
                    print(f"Wrote {target.name}.")
            return 0
        only = {i for i in args.only.split(",") if i}
        if (
            settings.provider == "vertex"
            and not only
            and (problem := _would_overwrite(args.out, args.cases, replace=args.replace_official))
        ):
            print(f"error: {problem}", file=sys.stderr)
            return 2
        return _run_cases(settings, only, args.out, args.cases)
    except PipelineError as error:
        print(f"error: {error.user_message}", file=sys.stderr)
        return 2


def _would_overwrite(out: Path | None, cases: Path, *, replace: bool) -> str:
    """Checked before the first model call. Saved answers and labels cannot be made again."""
    if out is not None:
        return f"{out} exists. Choose a new file." if out.exists() else ""
    if cases != CASES:
        return "a run of another case file needs --out."
    if (RESULTS.exists() or LABELS.exists()) and not replace:
        return (
            f"{RESULTS.name} or {LABELS.name} exists. Use --out for a new run. --replace-official "
            "overwrites both, including any labels people have filled in."
        )
    return ""


def rescore(path: Path, case_file: Path = CASES) -> int:
    """Apply today's labels and checks to saved plans, so runs are compared with one ruler.

    Cases that did not exist when the file was written, and extraction cases whose requirements
    were not saved, are left out.
    """
    saved = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["results"]}
    libraries = load_libraries()
    passed = strict = scored = 0
    totals: Counter[str] = Counter()
    for case in load_cases(case_file):
        result = saved.get(case["id"])
        if result is None:
            continue
        spec = case["input"]
        if spec["step"] == "plan" and "plan" in result:
            library = libraries[spec["student"]]
            wanted = spec["projects"]
            ids = [p.project_id for p in library.projects] if wanted == "all" else wanted
            plan = PortfolioPlan.model_validate(result["plan"])
            checks = check_plan(plan, case["expected"], library=library, project_ids=ids)
            totals.update(coverage_counts(plan, case["expected"]))
        elif spec["step"] == "extract" and "requirements" in result:
            posting = (FIXTURES / "postings" / f"{spec['posting']}.txt").read_text("utf-8")
            extraction = ExtractionResult(
                requirements=tuple(Requirement(**r) for r in result["requirements"]),
                run=RunInfo(generation_model="", real_model=True, prompt_version=""),
            )
            checks, _ = check_extraction(extraction, case["expected"], posting)
        else:
            print(f"{'-':8} {case['id']:12} nothing saved to score again")
            continue
        new = _scored(case, checks)
        scored += 1
        passed += new["passed"]
        strict += new["passed_without_review"]
        was = "pass" if result["passed"] else "FAIL"
        now = "pass" if new["passed"] else "FAIL"
        mark = now if was == now else f"{was}>{now}"
        print(f"{mark:10} {case['id']:12} {new['notes'][:140]}")
    print(f"{passed} of {scored} pass with today's checks.")
    print(f"{strict} of {scored} pass if 'needs review' does not count as found.")
    for name in ("supported", "unsupported"):
        parts = ", ".join(f"{k} {totals[f'{name}{s}']}" for k, s in _COVERAGE_KEYS.items())
        print(f"requirements labeled {name}: {parts}")
    return 0


def _run_cases(
    settings: Settings, only: set[str], out: Path | None = None, case_file: Path = CASES
) -> int:
    real = settings.provider == "vertex"
    cases = [c for c in load_cases(case_file) if not only or c["id"] in only]
    if not cases:
        print("error: no case has that ID", file=sys.stderr)
        return 2
    if not real:
        print("OFFLINE STAND-IN: no AI model is called. This checks the plumbing only.\n")
    runner = Runner(settings)
    results = []
    for case in cases:
        result = runner.run(case)
        results.append(result)
        if not real:
            # Pass or fail would look like a result, so only say whether the steps ran.
            stopped = result.get("generation_failed") or result.get("not_run")
            print(f"{'stopped' if stopped else 'ran':8} {result['id']}")
            continue
        mark = "not run" if result.get("not_run") else "pass" if result["passed"] else "FAIL"
        print(f"{mark:8} {result['id']:12} {result['notes'][:150]}")
    if not real:
        print(f"\n{len(results)} cases went through the pipeline. No scores: no model was called.")
        return 0
    print(json.dumps(summarize(results), indent=2))
    complete = not only and not any(r.get("not_run") for r in results)
    if complete and out is not None:
        write_results(settings, results, out, real=True)
        print(f"Wrote {out}.")
    elif complete:
        write_results(settings, results, RESULTS, real=True)
        write_label_sheet(results, LABELS)
        print(f"Wrote {RESULTS.name} and {LABELS.name}.")
    else:
        print("Not a complete run, so nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
