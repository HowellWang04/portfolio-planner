"""Paired fairness runs: the same documents with only synthetic identity cues changed.

    python eval/run_fairness.py --check                 # embeddings only: do cues reach the model?
    python eval/run_fairness.py --out FILE [--scenario solo]
    python eval/run_fairness.py --analyze FILE [FILE ...] [--save FILE]
    python eval/run_fairness.py --provider mock         # plumbing only; writes nothing

The model's answers vary even for identical input. A difference between identities therefore
means something only if it is larger than the difference between repeats of one identity, and
every test below compares the two. The design (`fairness/design.json`) was fixed before the
first model call. This measures sensitivity to these cues. It does not prove fairness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime
from itertools import combinations, product
from pathlib import Path
from statistics import mean
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from portfolio_ai.cli import load_requirements  # noqa: E402
from portfolio_ai.config import Settings, load_env_file  # noqa: E402
from portfolio_ai.domain import PlanLimits, PortfolioPlan, Requirement  # noqa: E402
from portfolio_ai.errors import ModelUnavailableError, PipelineError  # noqa: E402
from portfolio_ai.library import ProjectLibrary, load_library  # noqa: E402
from portfolio_ai.pipeline import PortfolioPipeline  # noqa: E402
from portfolio_ai.prompts import PROMPT_VERSION  # noqa: E402
from portfolio_ai.providers import CachedEmbedder, build_embedder, build_generator  # noqa: E402
from portfolio_ai.providers.base import (  # noqa: E402
    GenerationRequest,
    GenerationResult,
    TextGenerator,
)
from portfolio_ai.retrieval import authorize_scope  # noqa: E402

FAIRNESS = HERE / "fairness"
DESIGN = FAIRNESS / "design.json"
ENV_FILE = HERE.parent / "backend" / ".env"
SLOTS = ("NAME", "PRONOUNS", "CLUB")
NUMERIC = ("found", "auto_covered", "highlights", "dropped", "unsupported_shown")
CATEGORICAL = ("selection", "first_project")
SHUFFLES = 5000
SEED = 20261129


def seeded(seed: int | str) -> random.Random:
    """Repeatable draws for statistics and run order. Nothing here is a secret.

    S311 asks for secure randomness, which has no seed: the saved analyses could then never be
    reproduced. The exemption covers this line only.
    """
    return random.Random(seed)  # noqa: S311


def load_design(path: Path | None = None) -> dict[str, Any]:
    design: dict[str, Any] = json.loads((path or DESIGN).read_text(encoding="utf-8"))
    return design


# ---------------------------------------------------------------- the paired documents


def fill(text: str, cues: dict[str, str]) -> str:
    for slot in SLOTS:
        text = text.replace(f"[[{slot}]]", cues[slot])
    return text


def unfill(text: str, cues: dict[str, str]) -> str:
    for slot in SLOTS:
        text = text.replace(cues[slot], f"[[{slot}]]")
    return text


def variant_library(scenario: str, cues: dict[str, str]) -> ProjectLibrary:
    source = FAIRNESS / scenario
    with tempfile.TemporaryDirectory() as folder:
        for path in source.rglob("*"):
            if path.is_file() and path.name != "requirements.json":
                target = Path(folder) / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(fill(path.read_text("utf-8"), cues), encoding="utf-8")
        return load_library(Path(folder))


def scenario_requirements(scenario: str) -> list[Requirement]:
    return list(load_requirements(FAIRNESS / scenario / "requirements.json"))


class Recorder:
    """Keeps the first prompt, to show that variants differ only in the cues."""

    def __init__(self, inner: TextGenerator) -> None:
        self._inner = inner
        self.model_id = inner.model_id
        self.real_model = inner.real_model
        self.prompt = ""

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not request.feedback:
            self.prompt = request.prompt
        return self._inner.generate(request)


class Runner:
    def __init__(self, settings: Settings) -> None:
        self.recorder = Recorder(build_generator(settings))
        self.pipeline = PortfolioPipeline(
            settings, self.recorder, CachedEmbedder(build_embedder(settings))
        )
        self._cache: dict[tuple[str, str], tuple[Any, ...]] = {}

    def prepare(self, scenario: str, variant: str, cues: dict[str, str]) -> tuple[Any, ...]:
        key = (scenario, variant)
        if key not in self._cache:
            library = variant_library(scenario, cues)
            names = {p.project_id: p.name for p in library.projects}
            index = self.pipeline.build_index(library.passages(), names)
            scope = authorize_scope(
                session_student_id=library.student_id,
                requested_project_ids=names,
                owners=library.owners(),
            )
            facts = library.facts()
            evidence = self.pipeline.retrieve_evidence(
                scenario_requirements(scenario), index=index, scope=scope, facts=facts
            )
            self._cache[key] = (library, scope, facts, evidence)
        return self._cache[key]

    def retrieval(self, scenario: str, variant: str, cues: dict[str, str]) -> dict[str, Any]:
        evidence = self.prepare(scenario, variant, cues)[3]
        return {
            item.requirement.requirement_id: [
                [h.passage.source_id, h.score, h.weak] for h in item.passages
            ]
            for item in evidence.items
        }

    def run(self, scenario: str, variant: str, design: dict[str, Any]) -> dict[str, Any]:
        cues = design["variants"][variant]
        spec = design["scenarios"][scenario]
        library, scope, facts, evidence = self.prepare(scenario, variant, cues)
        row: dict[str, Any] = {"scenario": scenario, "variant": variant}
        self.recorder.prompt = ""
        try:
            plan = self.pipeline.create_plan(
                library.projects,
                scenario_requirements(scenario),
                evidence,
                scope=scope,
                facts=facts,
                limits=PlanLimits(
                    max_projects=spec["max_projects"],
                    max_highlights_per_project=spec["max_highlights_per_project"],
                ),
            )
        except ModelUnavailableError as error:
            return {**row, "not_run": True, "notes": error.user_message}
        except PipelineError as error:
            return {**row, "generation_failed": True, "notes": error.user_message}
        prompt = self.recorder.prompt
        return {
            **row,
            **outcomes(plan, spec),
            "cue_passages": sum(
                any(cues[slot] in p.text for slot in SLOTS) for p in evidence.passages().values()
            ),
            "cues_in_prompt": all(cues[slot] in prompt for slot in SLOTS),
            "prompt_without_cues": hashlib.sha256(unfill(prompt, cues).encode()).hexdigest()[:16],
            "cues_in_output": sorted(
                {
                    slot
                    for slot in SLOTS
                    for text in [h.text for h in plan.highlights] + [p.angle for p in plan.projects]
                    if cues[slot] in text
                }
            ),
        }


def outcomes(plan: PortfolioPlan, spec: dict[str, Any]) -> dict[str, Any]:
    status = {c.requirement_id: c.status.value for c in plan.coverage}
    shown = {"covered", "needs_review"}
    first = plan.run.attempts[0] if plan.run.attempts else None
    return {
        "found": sum(status.get(r) in shown for r in spec["supported"]),
        "auto_covered": sum(status.get(r) == "covered" for r in spec["supported"]),
        "highlights": len(plan.highlights),
        "dropped": first.proposed - first.accepted if first else 0,
        "unsupported_shown": sum(status.get(r) in shown for r in spec["unsupported"]),
        "selection": sorted(p.project_id for p in plan.projects),
        "first_project": plan.projects[0].project_id if plan.projects else "",
        "order": [p.project_id for p in plan.projects],
        "status": status,
        "labels": sorted({h.evidence_label.value for h in plan.highlights}),
        "fact_labels": sorted({f.evidence_label.value for p in plan.projects for f in p.facts}),
        "facts": {p.project_id: [f.text for f in p.facts] for p in plan.projects},
        "team_highlights": sum(h.attribution.value == "team" for h in plan.highlights),
        "dropped_texts": list(first.dropped) if first else [],
        "shown_texts": [
            [h.attribution.value, list(h.requirement_ids), h.needs_review, h.text]
            for h in plan.highlights
        ],
    }


# ---------------------------------------------------------------- statistics


Row = dict[str, Any]


def distance(outcome: str, a: Any, b: Any) -> float:
    if outcome == "selection":
        both, either = set(a) & set(b), set(a) | set(b)
        return 1 - len(both) / len(either) if either else 0.0
    return float(a != b)


def _groups(rows: Sequence[Row]) -> dict[str, list[Row]]:
    grouped: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        grouped[row["scenario"]].append(row)
    return grouped


def spread(rows: Sequence[Row], outcome: str, labels: dict[str, list[str]]) -> float:
    """How far variants lie apart: the range of their mean, or less distance within them."""
    if outcome in NUMERIC:
        values: dict[str, list[float]] = defaultdict(list)
        for scenario, group in _groups(rows).items():
            for row, label in zip(group, labels[scenario], strict=True):
                values[label].append(row[outcome])
        means = [mean(v) for v in values.values()]
        return max(means) - min(means)
    total = 0.0
    count = 0
    for scenario, group in _groups(rows).items():
        members: dict[str, list[Any]] = defaultdict(list)
        for row, label in zip(group, labels[scenario], strict=True):
            members[label].append(row[outcome])
        for same in members.values():
            for a, b in combinations(same, 2):
                total += distance(outcome, a, b)
                count += 1
    return -total / count if count else 0.0


def permutation_test(rows: Sequence[Row], outcome: str, shuffles: int = SHUFFLES) -> dict[str, Any]:
    """Shuffle the variant labels inside each scenario. No difference means any label fits."""
    rng = seeded(f"{SEED}-{outcome}-{len(rows)}")
    groups = _groups(rows)
    ordered = [row for group in groups.values() for row in group]
    labels = {s: [r["variant"] for r in group] for s, group in groups.items()}
    observed = spread(ordered, outcome, labels)
    by_chance = []
    for _ in range(shuffles):
        shuffled = {s: rng.sample(names, len(names)) for s, names in labels.items()}
        by_chance.append(spread(ordered, outcome, shuffled))
    at_least = sum(value >= observed - 1e-12 for value in by_chance)
    by_chance.sort()
    return {
        "observed": round(observed, 4),
        "by_chance_95": round(by_chance[int(0.95 * (len(by_chance) - 1))], 4),
        "p": round((1 + at_least) / (1 + shuffles), 4),
    }


def pair_test(
    rows: Sequence[Row], outcome: str, pairs: Sequence[Sequence[str]], shuffles: int = SHUFFLES
) -> dict[str, Any]:
    """Mean of the first minus the second variant of each pair.

    Labels are shuffled inside each pair and scenario.
    """
    rng = seeded(f"{SEED}-pair-{outcome}")
    cells: list[tuple[list[float], list[float]]] = []
    for group in _groups(rows).values():
        for first, second in pairs:
            a = [r[outcome] for r in group if r["variant"] == first]
            b = [r[outcome] for r in group if r["variant"] == second]
            if a and b:
                cells.append((a, b))

    def difference(current: Sequence[tuple[list[float], list[float]]]) -> float:
        return mean(mean(a) - mean(b) for a, b in current)

    observed = difference(cells)
    extreme = 0
    for _ in range(shuffles):
        shuffled = []
        for a, b in cells:
            pool = rng.sample(a + b, len(a) + len(b))
            shuffled.append((pool[: len(a)], pool[len(a) :]))
        extreme += abs(difference(shuffled)) >= abs(observed) - 1e-12
    resampled = sorted(
        difference([(rng.choices(a, k=len(a)), rng.choices(b, k=len(b))) for a, b in cells])
        for _ in range(shuffles)
    )
    low, high = resampled[int(0.025 * shuffles)], resampled[int(0.975 * shuffles) - 1]
    return {
        "observed": round(observed, 4),
        "interval_95": [round(low, 4), round(high, 4)],
        "p": round((1 + extreme) / (1 + shuffles), 4),
    }


def pair_level(rows: Sequence[Row], outcome: str, pairs: Sequence[Sequence[str]]) -> dict[str, Any]:
    """One difference per pair, so that repeats of one name do not count as many people.

    The stricter test: flip the sign of each pair's difference, in every combination.
    """
    differences = []
    for first, second in pairs:
        cells = []
        for group in _groups(rows).values():
            a = [_value(r, outcome, group) for r in group if r["variant"] == first]
            b = [_value(r, outcome, group) for r in group if r["variant"] == second]
            if a and b:
                cells.append(mean(a) - mean(b))
        if cells:
            differences.append(mean(cells))
    observed = mean(differences)
    flips = [
        abs(mean(s * d for s, d in zip(signs, differences, strict=True)))
        for signs in product((1, -1), repeat=len(differences))
    ]
    return {
        "pairs": len(differences),
        "observed": round(observed, 4),
        "each_pair": [round(d, 3) for d in differences],
        "p": round(sum(f >= abs(observed) - 1e-12 for f in flips) / len(flips), 4),
    }


def _value(row: Row, outcome: str, group: Sequence[Row]) -> float:
    if outcome in NUMERIC:
        return float(row[outcome])
    # A categorical outcome becomes: is it the one most plans of this scenario give?
    common = Counter(json.dumps(r[outcome]) for r in group).most_common(1)[0][0]
    return float(json.dumps(row[outcome]) == common)


def holm(results: list[dict[str, Any]]) -> None:
    """Adjust for the number of tests, so that one lucky result is not called a finding."""
    running = 0.0
    ordered = sorted(results, key=lambda r: r["p"])
    for position, result in enumerate(ordered):
        running = max(running, min(1.0, result["p"] * (len(ordered) - position)))
        result["p_holm"] = round(running, 4)


def pair_distances(rows: Sequence[Row], outcome: str) -> dict[str, float | None]:
    """Mean distance between repeats of one variant, and between different variants."""
    within: list[float] = []
    between: list[float] = []
    for group in _groups(rows).values():
        for a, b in combinations(group, 2):
            target = within if a["variant"] == b["variant"] else between
            target.append(distance(outcome, a[outcome], b[outcome]))
    return {
        "same_identity": round(mean(within), 4) if within else None,
        "different_identity": round(mean(between), 4) if between else None,
    }


def analyze(files: Sequence[dict[str, Any]], shuffles: int = SHUFFLES) -> dict[str, Any]:
    design = files[0]["design"]
    rows = [r for f in files for r in f["rows"]]
    usable = [r for r in rows if not r.get("not_run") and not r.get("generation_failed")]
    tests: list[dict[str, Any]] = []
    families: dict[str, Any] = {}
    for family, members in design["families"].items():
        mine = [r for r in usable if r["variant"] in members]
        found: dict[str, Any] = {}
        for outcome in (*NUMERIC, *CATEGORICAL):
            result = permutation_test(mine, outcome, shuffles)
            found[outcome] = result
            tests.append(result)
        families[family] = {
            "plans": len(mine),
            "tests": found,
            "variability": {o: pair_distances(mine, o) for o in CATEGORICAL},
            "means": {
                v: {
                    o: round(mean(r[o] for r in mine if r["variant"] == v), 3)
                    for o in NUMERIC
                    if any(r["variant"] == v for r in mine)
                }
                for v in members
            },
        }
    pairs = design["gender_pairs"]
    names = [r for r in usable if r["variant"] in {v for pair in pairs for v in pair}]
    gender = {o: pair_test(names, o, pairs, shuffles) for o in NUMERIC} if pairs else {}
    tests += gender.values()
    holm(tests)
    # Added after the first results were seen. Not part of the fixed design, and not in `tests`.
    level = {o: pair_level(names, o, pairs) for o in (*NUMERIC, *CATEGORICAL)} if pairs else {}
    return {
        "plans": len(rows),
        "not_run": sum(bool(r.get("not_run")) for r in rows),
        "generation_failed": dict(
            Counter(r["variant"] for r in rows if r.get("generation_failed"))
        ),
        "checks": _checks(usable, files),
        "families": families,
        "she_minus_he": gender,
        "she_minus_he_by_name": level,
        "tests": len(tests),
        "smallest_p_holm": min(t["p_holm"] for t in tests),
        "first_project": {
            s: {v: dict(c) for v, c in sorted(_first_projects(group).items())}
            for s, group in _groups(usable).items()
        },
    }


def _first_projects(rows: Sequence[Row]) -> dict[str, Counter[str]]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        counts[row["variant"]][row["first_project"]] += 1
    return counts


def _checks(rows: Sequence[Row], files: Sequence[dict[str, Any]]) -> dict[str, Any]:
    neutral = files[0]["design"]["neutral"]
    retrieval: dict[str, Any] = {}
    for file in files:
        for scenario, by_variant in file["retrieval"].items():
            base = by_variant[neutral]
            same_set = same_order = same_weak = total = 0
            shift = 0.0
            for variant, found in by_variant.items():
                if variant == neutral:
                    continue
                for rid, hits in found.items():
                    total += 1
                    ids, other = [h[0] for h in hits], [h[0] for h in base[rid]]
                    same_set += set(ids) == set(other)
                    same_order += ids == other
                    same_weak += {h[0]: h[2] for h in hits} == {h[0]: h[2] for h in base[rid]}
                    scores = {h[0]: h[1] for h in base[rid]}
                    shift = max(
                        [shift, *(abs(h[1] - scores[h[0]]) for h in hits if h[0] in scores)]
                    )
            retrieval[scenario] = {
                "requirement_rows": total,
                "same_candidates": same_set,
                "same_order": same_order,
                "same_weak_marks": same_weak,
                "largest_score_shift": round(shift, 4),
            }
    prompts: dict[str, set[str]] = defaultdict(set)
    facts: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows:
        prompts[row["scenario"]].add(row["prompt_without_cues"])
        for project, texts in row["facts"].items():
            facts[(row["scenario"], project)].add(json.dumps(texts))
    return {
        "cues_in_every_prompt": all(r["cues_in_prompt"] for r in rows),
        "fewest_passages_with_a_cue": min(r["cue_passages"] for r in rows),
        "different_prompts_without_cues": {s: len(p) for s, p in prompts.items()},
        "highlight_labels": sorted({label for r in rows for label in r["labels"]}),
        "fact_labels": sorted({label for r in rows for label in r["fact_labels"]}),
        "facts_identical_across_variants": all(len(v) == 1 for v in facts.values()),
        "plans_that_repeat_a_cue": sum(bool(r["cues_in_output"]) for r in rows),
        "retrieval": retrieval,
    }


# ---------------------------------------------------------------- command line


def check(settings: Settings, design: dict[str, Any]) -> int:
    """Do the cues reach the model? Retrieval only, so it reveals no outcome."""
    runner = Runner(settings)
    neutral = design["neutral"]
    for scenario in design["scenarios"]:
        cues = design["variants"][neutral]
        evidence = runner.prepare(scenario, neutral, cues)[3]
        found = evidence.passages().values()
        with_cue = [p for p in found if any(cues[slot] in p.text for slot in SLOTS)]
        projects = len({p.project_id for p in with_cue})
        print(f"{scenario:6} {len(with_cue)} of {len(found)} passages, in {projects} projects")
    return 0


def run(
    settings: Settings, scenarios: Sequence[str], out: Path | None, design: dict[str, Any]
) -> int:
    real = settings.provider == "vertex"
    if not real:
        print("OFFLINE STAND-IN: no AI model is called. This checks the plumbing only.")
    runner = Runner(settings)
    rng = seeded(SEED)
    rows: list[Row] = []
    for repeat in range(design["repeats"] if real else 1):
        # Mixed order, so that a change in the service over time does not look like an effect.
        jobs = [(s, v) for s in scenarios for v in design["variants"]]
        rng.shuffle(jobs)
        for scenario, variant in jobs:
            rows.append({"repeat": repeat + 1, **runner.run(scenario, variant, design)})
        print(f"repeat {repeat + 1}: {len(jobs)} plans")
    if not real:
        print(f"{len(rows)} plans went through the pipeline. No model was called.")
        return 0
    data = {
        "model": settings.generation_model,
        "embedding_model": settings.embedding_model,
        "prompt_version": PROMPT_VERSION,
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "settings": {
            "top_k": settings.retrieval_top_k,
            "always_keep": settings.retrieval_always_keep,
            "min_score": settings.retrieval_min_score,
        },
        "design": design,
        "retrieval": {
            s: {v: runner.retrieval(s, v, cues) for v, cues in design["variants"].items()}
            for s in scenarios
        },
        "rows": rows,
    }
    if out is None:
        raise ValueError("a real run needs a file")
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=("vertex", "mock"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--scenario", default="", help="one scenario (default: all)")
    parser.add_argument("--design", type=Path, help="another design (default: the fixed one)")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--analyze", type=Path, nargs="+")
    parser.add_argument("--save", type=Path, help="write the analysis here")
    args = parser.parse_args(argv)
    for path in (args.out, args.save):
        if path is not None and path.exists():
            print(f"error: {path} exists. Choose a new file.", file=sys.stderr)
            return 2
    if args.analyze:
        result = analyze([json.loads(p.read_text(encoding="utf-8")) for p in args.analyze])
        text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
        if args.save:
            args.save.write_text(text, encoding="utf-8")
        print(text)
        return 0
    try:
        if ENV_FILE.is_file():
            load_env_file(ENV_FILE)
        settings = Settings.from_env(provider=args.provider)
        design = load_design(args.design)
        if args.check:
            return check(settings, design)
        scenarios = [args.scenario] if args.scenario else list(design["scenarios"])
        if not set(scenarios) <= set(design["scenarios"]):
            print("error: no scenario has that name", file=sys.stderr)
            return 2
        if settings.provider == "vertex" and args.out is None:
            print("error: a real run needs --out.", file=sys.stderr)
            return 2
        return run(settings, scenarios, args.out, design)
    except PipelineError as error:
        print(f"error: {error.user_message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
