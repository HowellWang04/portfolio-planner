"""Command line demo.

python -m portfolio_ai demo --provider mock     # offline, no AI, no credentials
python -m portfolio_ai check-models             # one tiny call to each configured model
python -m portfolio_ai demo                     # the real thing, on Vertex AI
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from .config import Settings, load_env_file
from .domain import PlanLimits, Requirement
from .errors import (
    InputError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
    PipelineError,
)
from .extraction import confirm_requirements
from .library import ProjectLibrary, load_library
from .pipeline import PortfolioPipeline
from .render import (
    OFFLINE_BANNER,
    render_evidence,
    render_extraction,
    render_plan,
    render_requirements,
)
from .retrieval import authorize_scope

FIXTURES = Path(__file__).resolve().parents[2] / "eval" / "fixtures"
DEFAULT_LIBRARY = FIXTURES / "libraries" / "riley"
DEFAULT_POSTING = FIXTURES / "postings" / "northwind-backend.txt"


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # consoles that cannot print every character
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    try:
        _load_env(args.env_file)
        settings = Settings.from_env(
            provider=args.provider,
            generation_model=args.generation_model,
            embedding_model=args.embedding_model,
        )
        return _check_models(settings) if args.command == "check-models" else _demo(args, settings)
    except PipelineError as error:
        print(f"error: {error.user_message}", file=sys.stderr)
        if isinstance(error, InvalidModelOutputError):
            for problem in error.problems[:10]:
                print(f"  - {problem}", file=sys.stderr)
        if args.verbose and error.detail:
            print(f"detail: {error.detail}", file=sys.stderr)
        return _exit_code(error)


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--provider", choices=("vertex", "mock"), help="overrides MODEL_PROVIDER")
    common.add_argument("--generation-model", help="overrides GEMINI_MODEL")
    common.add_argument("--embedding-model", help="overrides EMBEDDING_MODEL")
    common.add_argument("--env-file", type=Path, help="default: .env in the current folder")
    common.add_argument("--verbose", action="store_true", help="log call sizes and error details")

    parser = argparse.ArgumentParser(prog="portfolio_ai", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "check-models", parents=[common], help="call each configured model once and report"
    )
    demo = commands.add_parser(
        "demo", parents=[common], help="run the pipeline on synthetic documents and a posting"
    )
    demo.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    demo.add_argument("--posting", type=Path, default=DEFAULT_POSTING)
    demo.add_argument("--projects", default="", help="comma-separated project IDs (default: all)")
    demo.add_argument(
        "--requirements", type=Path, help="use this checked list instead of extracting one"
    )
    demo.add_argument("--save-requirements", type=Path, help="write the extracted list, to edit")
    demo.add_argument(
        "--not-applicable", default="", help="comma-separated requirement IDs to leave out"
    )
    demo.add_argument("--until", choices=("requirements", "evidence", "plan"), default="plan")
    demo.add_argument("--max-projects", type=int, default=3)
    demo.add_argument("--max-highlights", type=int, default=3, help="per project")
    demo.add_argument(
        "--with-other-students",
        action="store_true",
        help="also index the other sample students, to show that the scope keeps them out",
    )
    demo.add_argument("--json", type=Path, help="write the full plan as JSON")
    return parser


def _load_env(env_file: Path | None) -> None:
    if env_file is not None and not env_file.is_file():
        raise InputError(f"{env_file} does not exist.")
    path = env_file or Path(".env")
    if path.is_file():
        load_env_file(path)


def _check_models(settings: Settings) -> int:
    if settings.provider == "mock":
        print("MODEL_PROVIDER is mock, so there is no model to check.")
        return 0
    settings.require_vertex()
    from .providers.vertex import check_models

    rows = check_models(settings)
    for what, model_id, result in rows:
        print(f"{what:11} {model_id:28} {result}")
    return 0 if all(result.startswith("ok") for _, _, result in rows) else 2


def _demo(args: argparse.Namespace, settings: Settings) -> int:
    try:
        limits = PlanLimits(
            max_projects=args.max_projects, max_highlights_per_project=args.max_highlights
        )
    except ValidationError:
        raise InputError("--max-projects and --max-highlights must be between 1 and 8.") from None
    library = load_library(args.library)
    pipeline = PortfolioPipeline.from_settings(settings)
    if settings.provider == "mock":
        print(f"{OFFLINE_BANNER}\n")

    # 1. Requirements. In the application, the student confirms each one.
    if args.requirements:
        requirements = load_requirements(args.requirements)
        print(render_requirements(requirements))
    else:
        extraction = pipeline.extract_requirements(_read(args.posting))
        requirements = confirm_requirements(
            extraction.requirements, not_applicable=_split(args.not_applicable)
        )
        print(render_requirements(requirements))
        print(render_extraction(extraction))
        print("  Confirmed automatically for this demo. In the application the student does this.")
    if args.save_requirements:
        data = {"requirements": [r.model_dump(mode="json") for r in requirements]}
        args.save_requirements.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"  Wrote {args.save_requirements}")
    if args.until == "requirements":
        return 0

    # 2. Evidence, only from this student's chosen projects.
    names = {p.project_id: p.name for p in library.projects}
    scope = authorize_scope(
        session_student_id=library.student_id,
        requested_project_ids=_split(args.projects) or names,
        owners=library.owners(),
    )
    indexed = [library, *(_other_students(args.library) if args.with_other_students else [])]
    passages = [p for item in indexed for p in item.passages()]
    all_names = {p.project_id: p.name for item in indexed for p in item.projects}
    index = pipeline.build_index(passages, all_names)
    facts = library.facts()
    evidence = pipeline.retrieve_evidence(requirements, index=index, scope=scope, facts=facts)
    print(
        f"\nIndexed {len(passages)} passages from {len(indexed)} student(s). "
        f"Searching {len(scope.project_ids)} project(s) of '{scope.student_id}' only."
    )
    print(render_evidence(evidence, names))
    if args.until == "evidence":
        return 0

    # 3. Plan.
    plan = pipeline.create_plan(
        library.projects, requirements, evidence, scope=scope, facts=facts, limits=limits
    )
    print(f"\n{render_plan(plan, library.projects)}")
    if args.json:
        args.json.write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"\nWrote {args.json}")
    return 0


def load_requirements(path: Path) -> list[Requirement]:
    try:
        items = json.loads(_read(path))["requirements"]
        return [Requirement(**item) for item in items]
    except (KeyError, TypeError, ValueError) as error:
        raise InputError(f"{path} is not a valid requirement list.", detail=str(error)) from error


def _other_students(library: Path) -> list[ProjectLibrary]:
    folder = library.resolve()
    siblings = sorted(p for p in folder.parent.iterdir() if (p / "library.json").is_file())
    return [load_library(p) for p in siblings if p != folder]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise InputError(f"{path} could not be read.", detail=str(error)) from error


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _exit_code(error: PipelineError) -> int:
    if isinstance(error, InvalidModelOutputError):
        return 4
    return 3 if isinstance(error, ModelUnavailableError | ModelRefusedError) else 2
