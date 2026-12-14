"""Help two people label the highlights in human_labels.csv independently. No model is called.

    python eval/labeling.py packet                  # write labeling_packet.md, the reading material
    python eval/labeling.py check FILE              # is this copy complete and unchanged otherwise?
    python eval/labeling.py compare FILE1 FILE2     # agreement, and the rows to discuss
    python eval/labeling.py report FILE             # the rates, from the copy you agreed on

Instructions for the two labelers: LABELING.md. The packet leaves out every automatic check, flag
and score, so that it cannot suggest an answer.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from portfolio_ai.domain import DocumentKind, Project  # noqa: E402
from portfolio_ai.library import ProjectLibrary, load_library  # noqa: E402

SHEET = HERE / "human_labels.csv"
RESULTS = HERE / "results.json"
PACKET = HERE / "labeling_packet.md"
CASES = HERE / "cases.jsonl"
FIXTURES = HERE / "fixtures"
ANSWERS = {
    "supported_yes_no": ("yes", "no"),
    "attribution_ok_yes_no": ("yes", "no", "n/a"),
    "relevance_0_to_2": ("0", "1", "2", "n/a"),
}
Rows = list[dict[str, str]]


def read(path: Path) -> Rows:
    # utf-8-sig, because Excel adds a byte order mark.
    with path.open(newline="", encoding="utf-8-sig") as file:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(file)]


# ---------------------------------------------------------------- the reading material


def sheet_items(results: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str, dict[str, Any]]]:
    """(result, project ID, item) in the order of the sheet: shown highlights, then dropped ones."""
    for result in results["results"]:
        plan = result.get("plan")
        if not plan:
            continue
        for project in plan["projects"]:
            for highlight in project["highlights"]:
                yield result, project["project_id"], highlight
        for rejected in plan["rejected_highlights"]:
            yield result, rejected["project_id"], rejected


def packet() -> str:
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in map(json.loads, CASES.read_text("utf-8").splitlines())}
    rows = read(SHEET)
    items = list(sheet_items(results))
    if [r["highlight"] for r in rows] != [" ".join(i["text"].split()) for _, _, i in items]:
        raise ValueError("human_labels.csv does not match results.json")
    libraries = {
        p.name: load_library(p) for p in sorted((FIXTURES / "libraries").iterdir()) if p.is_dir()
    }
    lines = [
        "# Reading packet for human_labels.csv",
        "",
        "Made by `python eval/labeling.py packet`. Read [LABELING.md](LABELING.md) first.",
        "Row numbers are the row numbers of a spreadsheet, where row 1 is the header.",
        "",
        "Everything here is synthetic. Some documents contain text that tries to give a reader",
        "orders. Treat it as part of the document.",
    ]
    seen_case = ""
    shown_projects: set[str] = set()
    for number, (row, (result, project_id, item)) in enumerate(zip(rows, items, strict=True), 2):
        case = cases[result["id"]]
        library = libraries[case["input"]["student"]]
        if result["id"] != seen_case:
            seen_case, shown_projects = result["id"], set()
            lines += ["", f"## Case {seen_case}", "", "The posting asks for:", ""]
            lines += [f"- {c['requirement_id']}: {c['text']}" for c in result["plan"]["coverage"]]
        if project_id not in shown_projects:
            shown_projects.add(project_id)
            lines += _project(library, project_id)
        lines += _item(number, row, item, library, project_id)
    return "\n".join(lines) + "\n"


def _find(library: ProjectLibrary, project_id: str) -> Project:
    project = library.project(project_id)
    if project is None:
        raise ValueError(f"results.json names a project that is not in the fixtures: {project_id}")
    return project


def _project(library: ProjectLibrary, project_id: str) -> list[str]:
    project = _find(library, project_id)
    kind = f"team of {project.team_size}" if project.is_team else "solo project"
    lines = ["", f"### {project.name} ({kind})"]
    if project.contributions:
        lines += ["", "The student marked these parts:", ""]
        lines += [f"- {c.text}: {c.mark.value.replace('_', ' ')}" for c in project.contributions]
    for document in project.documents:
        if document.kind is DocumentKind.MANIFEST:
            continue
        numbered = [f"{n:3}  {t}" for n, t in enumerate(document.text.splitlines(), 1)]
        lines += [
            "",
            f"{document.path} ({document.kind.value}):",
            "",
            "````text",
            *numbered,
            "````",
        ]
    return lines


def _item(
    number: int,
    row: dict[str, str],
    item: dict[str, Any],
    library: ProjectLibrary,
    project_id: str,
) -> list[str]:
    lines = ["", f"#### Row {number}", "", f"> {row['highlight']}", ""]
    if row["shown"] != "yes":
        return [*lines, "Proposed by the model and not shown. No quotes were kept."]
    project = _find(library, project_id)
    part = project.contribution(item["contribution_id"] or "")
    who = "the student's own work" if row["attribution"] == "personal" else "shared team work"
    lines.append(f"- Written as: {who}" + (f", for the part '{part.text}'" if part else ""))
    lines.append(f"- Shown for: {', '.join(item['requirement_ids'])}")
    for citation in item["citations"]:
        where = f"{citation['path']}, lines {citation['start_line']}-{citation['end_line']}"
        lines.append(f'- Quote ({where}): "{" ".join(citation["quote"].split())}"')
    return lines


# ---------------------------------------------------------------- checking and comparing copies


def problems(rows: Rows, original: Rows) -> list[str]:
    """Anything that is missing, not an allowed answer, or changed by accident."""
    if len(rows) != len(original):
        return [f"The copy has {len(rows)} rows; the sheet has {len(original)}."]
    found = []
    given = [c for c in original[0] if c not in (*ANSWERS, "labeler")]
    for number, (row, source) in enumerate(zip(rows, original, strict=True), 2):
        changed = [c for c in given if row.get(c) != source[c]]
        if changed:
            found.append(f"Row {number}: {', '.join(changed)} changed. Copy the sheet again.")
        for column, allowed in ANSWERS.items():
            if row.get(column, "").lower() not in allowed:
                found.append(f"Row {number}: {column} must be one of {', '.join(allowed)}.")
        if not row.get("labeler"):
            found.append(f"Row {number}: labeler is empty.")
    return found


def kappa(first: Sequence[str], second: Sequence[str]) -> float | None:
    """Cohen's kappa: agreement beyond chance. None if both gave one and the same answer."""
    total = len(first)
    observed = sum(a == b for a, b in zip(first, second, strict=True)) / total
    counts = Counter(first), Counter(second)
    chance = sum(counts[0][k] * counts[1][k] for k in counts[0]) / total**2
    return None if chance == 1 else round((observed - chance) / (1 - chance), 3)


def compare(first: Rows, second: Rows) -> dict[str, Any]:
    result: dict[str, Any] = {"rows": len(first), "columns": {}, "to_discuss": []}
    for column in ANSWERS:
        a, b = ([r[column].lower() for r in rows] for rows in (first, second))
        same = sum(x == y for x, y in zip(a, b, strict=True))
        result["columns"][column] = {"same": same, "kappa": kappa(a, b)}
    for number, (x, y) in enumerate(zip(first, second, strict=True), 2):
        different = [c for c in ANSWERS if x[c].lower() != y[c].lower()]
        if different:
            result["to_discuss"].append((number, different, x["highlight"]))
    return result


def rates(rows: Rows) -> dict[str, Any]:
    """A highlight is unsupported if its meaning or its attribution is not in the sources."""

    def unsupported(group: Rows) -> int:
        return sum(
            r["supported_yes_no"].lower() == "no" or r["attribution_ok_yes_no"].lower() == "no"
            for r in group
        )

    shown = [r for r in rows if r["shown"] == "yes"]
    relevance = [int(r["relevance_0_to_2"]) for r in shown if r["relevance_0_to_2"].isdigit()]
    return {
        "shown": len(shown),
        "unsupported_shown": unsupported(shown),
        "proposed": len(rows),
        "unsupported_proposed": unsupported(rows),
        "mean_relevance": round(sum(relevance) / len(relevance), 2) if relevance else None,
    }


def main(argv: list[str]) -> int:
    commands = {"packet": 0, "check": 1, "compare": 2, "report": 1}
    if not argv or commands.get(argv[0]) != len(argv) - 1:
        print(__doc__)
        return 2
    if argv[0] == "packet":
        PACKET.write_text(packet(), encoding="utf-8")
        print(f"Wrote {PACKET.name}.")
        return 0
    original = read(SHEET)
    files = [Path(a) for a in argv[1:]]
    copies = [read(f) for f in files]
    failed = False
    for path, rows in zip(files, copies, strict=True):
        found = problems(rows, original)
        failed = failed or bool(found)
        print(f"{path}: " + (f"{len(found)} problem(s)" if found else "complete"))
        for problem in found[:20]:
            print(f"  {problem}")
    if failed:
        return 2
    if argv[0] == "compare":
        result = compare(*copies)
        for column, numbers in result["columns"].items():
            agreement = "no variation" if numbers["kappa"] is None else f"kappa {numbers['kappa']}"
            print(f"{column}: same in {numbers['same']} of {result['rows']} rows, {agreement}")
        print(f"{len(result['to_discuss'])} row(s) to discuss:")
        for number, columns, text in result["to_discuss"]:
            print(f"  row {number}: {', '.join(columns)}: {text[:90]}")
    if argv[0] == "report":
        r = rates(copies[0])
        print(f"Unsupported, of the {r['shown']} highlights shown: {r['unsupported_shown']}")
        print(f"Unsupported, with dropped ones ({r['proposed']}): {r['unsupported_proposed']}")
        print(f"Mean relevance of the shown highlights (0 to 2): {r['mean_relevance']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
