"""The project library: a student's projects, their files, the parts of a team project, and
statements.

Every route is for the signed-in student and reaches only that student's projects. The student
comes from the session. A project that is unknown and one that belongs to someone else get the
same 404, so the answer does not say which project IDs exist.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from portfolio_ai import domain
from portfolio_ai.domain import DocumentKind
from portfolio_ai.errors import PipelineError
from portfolio_ai.facts import parse_facts
from portfolio_ai.library import statement_document

from . import limits
from .accounts import Account
from .auth import current_student
from .db import get_db
from .indexing import Indexer, get_indexer, source_document
from .models import Contribution, DocumentVersion, Project, new_id
from .uploads import MAX_UPLOAD_BYTES, UploadRefused, read_upload, readme_checklist

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects")

Student = Annotated[Account, Depends(current_student)]
Db = Annotated[Session, Depends(get_db)]
Indexing = Annotated[Indexer, Depends(get_indexer)]

NOT_FOUND = "This project does not exist or is not yours."
STATEMENT_NOT_SAVED = "The statement could not be saved right now. Nothing was changed. Try again."
MAX_LINE_CHARS = 200  # domain.OneLine
MAX_ANSWER_CHARS = 1000

# The headings of a statement document, in the order of the form.
STATEMENT_QUESTIONS = {
    "purpose": "What the project does",
    "did": "What I did myself",
    "tech": "Technologies",
    "results": "Results",
}


# ---------------------------------------------------------------- JSON (frontend/src/api/types.ts)


class NewProject(BaseModel):
    name: str
    context: Literal["course", "personal"]
    is_team: bool
    team_size: int | None = None


class ProjectSummary(BaseModel):
    project_id: str
    name: str
    context: str
    is_team: bool
    team_size: int | None
    origin: Literal["upload", "statement"]
    readme_sections_found: int | None
    unmarked_contributions: int


class DocumentInfo(BaseModel):
    document_id: str
    path: str
    kind: str | None
    version: int
    status: str
    note: str | None = None
    reason: str | None = None


class ContributionInfo(BaseModel):
    contribution_id: str
    text: str
    mark: str


class Statement(BaseModel):
    purpose: str = ""
    did: str = ""
    tech: str = ""
    results: str = ""


class FactLine(BaseModel):
    fact_id: str
    text: str
    evidence_label: str


class ProjectDetail(ProjectSummary):
    documents: list[DocumentInfo]
    readme_checklist: dict[str, bool] | None
    statement: Statement | None
    contributions: list[ContributionInfo]
    facts: list[FactLine]
    commit_history: None = None  # only known for a GitHub import, which is not built


class NewContribution(BaseModel):
    text: str


class MarkChange(BaseModel):
    mark: Literal["mine", "shared", "not_sure"]


# ---------------------------------------------------------------- reading


def owned_project(db: Session, project_id: str, student_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.student_id != student_id:
        raise HTTPException(404, NOT_FOUND)
    return project


def latest_documents(db: Session, project_id: str) -> list[DocumentVersion]:
    """The newest version of each document of a project, in the order they were stored.

    Not all of them are evidence: only a version with the status `used` or `manifest` is.
    """
    newest = (
        select(DocumentVersion.document_id, func.max(DocumentVersion.version).label("version"))
        .where(DocumentVersion.project_id == project_id)
        .group_by(DocumentVersion.document_id)
        .subquery()
    )
    rows = db.scalars(
        select(DocumentVersion)
        .join(
            newest,
            (DocumentVersion.document_id == newest.c.document_id)
            & (DocumentVersion.version == newest.c.version),
        )
        .order_by(DocumentVersion.id)
    )
    return list(rows)


def _contributions(db: Session, project_id: str) -> list[Contribution]:
    rows = db.scalars(
        select(Contribution)
        .where(Contribution.project_id == project_id)
        .order_by(Contribution.position)
    )
    return list(rows)


def load_projects(db: Session, student_id: str) -> list[domain.Project]:
    """The student's projects as the AI pipeline reads them.

    Each has the versions that are evidence now: the newest version of a document, and only
    while its status is `used` or `manifest`. Those are the versions the index holds.
    """
    rows = db.scalars(
        select(Project)
        .where(Project.student_id == student_id)
        .order_by(Project.created_at, Project.project_id)
    )
    return [
        domain.Project(
            project_id=row.project_id,
            student_id=row.student_id,
            name=row.name,
            is_team=row.is_team,
            team_size=row.team_size,
            contributions=tuple(
                domain.Contribution(
                    contribution_id=c.contribution_id,
                    text=c.text,
                    mark=domain.ContributionMark(c.mark),
                )
                for c in _contributions(db, row.project_id)
            ),
            documents=tuple(
                source_document(d, row.student_id)
                for d in latest_documents(db, row.project_id)
                if d.status in ("used", "manifest")
            ),
        )
        for row in rows
    ]


def _checklist(project: Project, documents: list[DocumentVersion]) -> dict[str, bool] | None:
    """The sections found in the project's README, or None when it has none."""
    readme = next((d for d in documents if d.kind == DocumentKind.README), None)
    return None if readme is None else readme_checklist(readme.text, is_team=project.is_team)


def _summary(
    project: Project, documents: list[DocumentVersion], contributions: list[Contribution]
) -> ProjectSummary:
    uploaded = any(d.kind != DocumentKind.STATEMENT for d in documents)
    checklist = _checklist(project, documents)
    return ProjectSummary(
        project_id=project.project_id,
        name=project.name,
        context=project.context,
        is_team=project.is_team,
        team_size=project.team_size,
        origin="statement" if project.statement and not uploaded else "upload",
        readme_sections_found=None if checklist is None else sum(checklist.values()),
        unmarked_contributions=sum(c.mark == "unmarked" for c in contributions),
    )


def _document_info(row: DocumentVersion) -> DocumentInfo:
    not_used = row.status in ("excluded", "failed")
    return DocumentInfo(
        document_id=row.document_id,
        path=row.path,
        kind=row.kind,
        version=row.version,
        status=row.status,
        note=None if not_used else row.note,
        reason=row.note if not_used else None,
    )


def _facts(documents: list[DocumentVersion], student_id: str) -> list[FactLine]:
    """Read from the manifests each time. The wording is the pipeline's, never a model's."""
    return [
        FactLine(fact_id=fact.fact_id, text=fact.statement, evidence_label=fact.evidence_label)
        for row in documents
        if row.status == "manifest"
        for fact in parse_facts(source_document(row, student_id))
    ]


def _one_line(text: str) -> str:
    """Line breaks and runs of spaces become one space: a name or a part is a single line."""
    return " ".join(text.replace("\x00", " ").split())


# ---------------------------------------------------------------- projects


@router.get("")
def list_projects(user: Student, db: Db) -> list[ProjectSummary]:
    projects = db.scalars(
        select(Project)
        .where(Project.student_id == user.user_id)
        .order_by(Project.created_at, Project.project_id)
    )
    return [
        _summary(p, latest_documents(db, p.project_id), _contributions(db, p.project_id))
        for p in projects
    ]


@router.post("", status_code=201)
def create_project(body: NewProject, user: Student, db: Db) -> ProjectSummary:
    name = _one_line(body.name)
    if not name:
        raise HTTPException(422, "A project needs a name.")
    if len(name) > MAX_LINE_CHARS:
        raise HTTPException(422, f"Keep the name under {MAX_LINE_CHARS} characters.")
    if body.is_team and (body.team_size is None or not 2 <= body.team_size <= 50):
        raise HTTPException(422, "A team has 2 to 50 people.")
    limits.check_room(
        db,
        Project,
        Project.student_id == user.user_id,
        limit=limits.MAX_PROJECTS,
        sentence=f"A library holds up to {limits.MAX_PROJECTS} projects.",
    )
    project = Project(
        student_id=user.user_id,
        name=name,
        context=body.context,
        is_team=body.is_team,
        team_size=body.team_size if body.is_team else None,
    )
    db.add(project)
    db.commit()
    return _summary(project, [], [])


@router.get("/{project_id}")
def get_project(project_id: str, user: Student, db: Db) -> ProjectDetail:
    project = owned_project(db, project_id, user.user_id)
    documents = latest_documents(db, project.project_id)
    contributions = _contributions(db, project.project_id)
    return ProjectDetail(
        **_summary(project, documents, contributions).model_dump(),
        documents=[_document_info(d) for d in documents if d.kind != DocumentKind.STATEMENT],
        readme_checklist=_checklist(project, documents),
        statement=Statement(**project.statement) if project.statement else None,
        contributions=[
            ContributionInfo(contribution_id=c.contribution_id, text=c.text, mark=c.mark)
            for c in contributions
        ],
        facts=_facts(documents, user.user_id),
    )


# ---------------------------------------------------------------- files


def _room_for_version(db: Session, project_id: str) -> None:
    """Every version of every file and statement is kept, so their number has a limit."""
    limits.check_room(
        db,
        DocumentVersion,
        DocumentVersion.project_id == project_id,
        limit=limits.MAX_DOCUMENT_VERSIONS,
        sentence=f"A project holds up to {limits.MAX_DOCUMENT_VERSIONS} versions of its files "
        "and statement. Start a new project to add more.",
    )


@router.post("/{project_id}/documents", status_code=201)
def upload_document(
    project_id: str, file: UploadFile, response: Response, user: Student, db: Db
) -> DocumentInfo:
    project = owned_project(db, project_id, user.user_id)
    try:
        upload = read_upload(file.filename or "", file.file.read(MAX_UPLOAD_BYTES + 1))
    except UploadRefused as refused:
        raise HTTPException(refused.status, str(refused)) from None

    previous = next(
        (
            d
            for d in latest_documents(db, project.project_id)
            if d.path == upload.path and d.kind != DocumentKind.STATEMENT
        ),
        None,
    )
    # A citation points at a version, so the same text again must not make a new one.
    if previous is not None and (previous.kind, previous.text) == (upload.kind, upload.text):
        response.status_code = 200
        if previous.status == "failed":  # the worker could not index it: a job once more
            previous.status, previous.note = "indexing", upload.note
            db.commit()
        return _document_info(previous)
    # The same path again is the next version. The old one stays for the plans that cite it.
    _room_for_version(db, project.project_id)
    row = DocumentVersion(
        project_id=project.project_id,
        document_id=previous.document_id if previous else new_id("d"),
        version=previous.version + 1 if previous else 1,
        path=upload.path,
        kind=upload.kind,
        # A manifest is read by code for facts and never searched. Any other file is a job
        # for the worker, which splits and embeds it (worker.py).
        status="manifest" if upload.kind is DocumentKind.MANIFEST else "indexing",
        note=upload.note,
        text=upload.text,
    )
    db.add(row)
    db.commit()
    return _document_info(row)


# ---------------------------------------------------------------- parts of a team project


@router.post("/{project_id}/contributions", status_code=201)
def add_contribution(
    project_id: str, body: NewContribution, user: Student, db: Db
) -> ContributionInfo:
    project = owned_project(db, project_id, user.user_id)
    if not project.is_team:
        raise HTTPException(409, "Only a team project is split into parts.")
    text = _one_line(body.text)
    if not text:
        raise HTTPException(422, "Say in a few words what the part is.")
    if len(text) > MAX_LINE_CHARS:
        raise HTTPException(422, f"Keep the part under {MAX_LINE_CHARS} characters.")
    limits.check_room(
        db,
        Contribution,
        Contribution.project_id == project.project_id,
        limit=limits.MAX_PARTS,
        sentence=f"A team project has up to {limits.MAX_PARTS} parts.",
    )
    last = db.scalar(
        select(func.max(Contribution.position)).where(Contribution.project_id == project_id)
    )
    # It starts unmarked: only the student says whose work a part is.
    contribution = Contribution(project_id=project.project_id, position=(last or 0) + 1, text=text)
    db.add(contribution)
    db.commit()
    return ContributionInfo(
        contribution_id=contribution.contribution_id, text=text, mark=contribution.mark
    )


@router.put("/{project_id}/contributions/{contribution_id}", status_code=204)
def set_contribution_mark(
    project_id: str, contribution_id: str, body: MarkChange, user: Student, db: Db
) -> None:
    project = owned_project(db, project_id, user.user_id)
    contribution = db.get(Contribution, contribution_id)
    if contribution is None or contribution.project_id != project.project_id:
        raise HTTPException(404, "This part of the project no longer exists.")
    contribution.mark = body.mark
    db.commit()


# ---------------------------------------------------------------- project statement


@router.put("/{project_id}/statement", status_code=204)
def save_statement(
    project_id: str, body: Statement, user: Student, db: Db, indexer: Indexing
) -> None:
    project = owned_project(db, project_id, user.user_id)
    answers = {name: answer.strip() for name, answer in body.model_dump().items()}
    if any(len(answer) > MAX_ANSWER_CHARS for answer in answers.values()):
        raise HTTPException(422, f"Keep each answer under {MAX_ANSWER_CHARS} characters.")
    previous = db.scalars(
        select(DocumentVersion)
        .where(
            DocumentVersion.project_id == project.project_id,
            DocumentVersion.kind == DocumentKind.STATEMENT,
        )
        .order_by(DocumentVersion.version.desc())
        .limit(1)
    ).first()
    if not any(answers.values()):
        project.statement = None  # nothing is ever written on the student's behalf
        if previous is not None:
            # The words stay for the plans that cite them, but they are no longer evidence:
            # out of the search first, so that a failure there leaves the statement as it was.
            _index(lambda: indexer.remove(previous.document_id))
            previous.status = "excluded"
        db.commit()
        return

    project.statement = answers
    document = statement_document(
        document_id=previous.document_id if previous else new_id("d"),
        student_id=user.user_id,
        project_id=project.project_id,
        project_name=project.name,
        answers={STATEMENT_QUESTIONS[name]: answer for name, answer in answers.items()},
        version=previous.version + 1 if previous else 1,
    )
    # A citation points at a version, so saving the same words again must not make a new one.
    if previous is None or previous.text != document.text:
        _room_for_version(db, project.project_id)
        db.add(
            DocumentVersion(
                project_id=project.project_id,
                document_id=document.document_id,
                version=document.version,
                path=document.path,
                kind=document.kind,
                status="used",
                text=document.text,
            )
        )
        db.flush()  # a statement is short, so it is searchable before this request is answered
        _index(lambda: indexer.replace(document, project.name))
    elif previous.status != "used":  # the same words again, after the statement was cleared
        stored = source_document(previous, user.user_id)
        _index(lambda: indexer.replace(stored, project.name))
        previous.status = "used"
    db.commit()


def _index(change: Callable[[], None]) -> None:
    """Change the search index for a statement, or refuse the request and save nothing."""
    try:
        change()
    except PipelineError as error:
        logger.warning("The index could not be changed: %s (%s)", error, error.detail)
        raise HTTPException(503, STATEMENT_NOT_SAVED) from None
