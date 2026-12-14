"""A student's project library: loading one from disk, and what the pipeline derives from it."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Self

from pydantic import model_validator

from .chunking import split_document
from .domain import (
    MAX_DOCUMENT_CHARS,
    Contribution,
    DocumentKind,
    Frozen,
    Identifier,
    ObservedFact,
    Passage,
    Project,
    SourceDocument,
)
from .errors import InputError
from .facts import parse_facts

MAX_FILE_BYTES = 800_000


class ProjectLibrary(Frozen):
    student_id: Identifier
    projects: tuple[Project, ...]

    @model_validator(mode="after")
    def _check_owner(self) -> Self:
        ids = [p.project_id for p in self.projects]
        if len(ids) != len(set(ids)):
            raise ValueError("a project ID is repeated")
        if any(p.student_id != self.student_id for p in self.projects):
            raise ValueError("a project belongs to another student")
        documents = [d.document_id for p in self.projects for d in p.documents]
        if len(documents) != len(set(documents)):
            raise ValueError("a document ID is repeated")
        return self

    def project(self, project_id: str) -> Project | None:
        return next((p for p in self.projects if p.project_id == project_id), None)

    def passages(self) -> list[Passage]:
        return [x for p in self.projects for d in p.documents for x in split_document(d)]

    def facts(self) -> list[ObservedFact]:
        return [f for p in self.projects for d in p.documents for f in parse_facts(d)]

    def owners(self) -> dict[str, str]:
        """Project ID to owner. In the application this comes from the database."""
        return {p.project_id: p.student_id for p in self.projects}


def statement_document(
    *,
    document_id: str,
    student_id: str,
    project_id: str,
    project_name: str,
    answers: Mapping[str, str],
    version: int = 1,
) -> SourceDocument:
    """Turn the project statement form into a self-reported document.

    Blank answers are left out. Nothing is ever written on the student's behalf.
    """
    sections = [f"# Project statement: {project_name}"]
    for question, answer in answers.items():
        if answer.strip():
            sections.append(f"## {question}\n\n{answer.strip()}")
    return SourceDocument(
        document_id=document_id,
        student_id=student_id,
        project_id=project_id,
        kind=DocumentKind.STATEMENT,
        path="Project statement",
        version=version,
        text="\n\n".join(sections) + "\n",
    )


def load_library(directory: Path) -> ProjectLibrary:
    """Read `library.json` and the documents it lists. Files outside the folder are refused."""
    root = directory.resolve()
    manifest = root / "library.json"
    if not manifest.is_file():
        raise InputError(f"No library.json in {directory}.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        student_id = data["student_id"]
        projects = tuple(_load_project(root, student_id, item) for item in data["projects"])
        return ProjectLibrary(student_id=student_id, projects=projects)
    except (KeyError, TypeError, ValueError) as error:  # ValidationError is a ValueError
        raise InputError(f"The library in {directory} is not valid.", detail=str(error)) from error


def _load_project(root: Path, student_id: str, item: dict[str, Any]) -> Project:
    project_id = item["project_id"]
    documents = tuple(
        SourceDocument(
            document_id=doc["document_id"],
            student_id=student_id,
            project_id=project_id,
            kind=DocumentKind(doc["kind"]),
            path=doc["path"],
            version=doc.get("version", 1),
            text=_read_text(root, doc["file"]),
        )
        for doc in item.get("documents", [])
    )
    return Project(
        project_id=project_id,
        student_id=student_id,
        name=item["name"],
        is_team=item["is_team"],
        team_size=item.get("team_size"),
        contributions=tuple(Contribution(**c) for c in item.get("contributions", [])),
        documents=documents,
    )


def _read_text(root: Path, relative: str) -> str:
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise InputError(f"{relative} is outside the library folder.")
    if not path.is_file():
        raise InputError(f"{relative} does not exist in the library folder.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise InputError(f"{relative} is larger than {MAX_FILE_BYTES // 1000} KB.")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise InputError(f"{relative} is not UTF-8 text.") from error
    if len(text) > MAX_DOCUMENT_CHARS:
        raise InputError(f"{relative} is longer than {MAX_DOCUMENT_CHARS} characters.")
    return text.replace("\r\n", "\n").replace("\r", "\n")
