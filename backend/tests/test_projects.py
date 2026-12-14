"""The project library endpoints: projects, files, the parts of a team project, statements."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import FIXTURES
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_app_auth import PASSWORD, SETTINGS
from test_index import MemoryIndex
from test_uploads import make_pdf

from app.main import create_app
from app.models import DocumentVersion
from app.projects import NOT_FOUND, latest_documents, source_document
from app.worker import run_pending
from portfolio_ai.chunking import split_document
from portfolio_ai.domain import Contribution, EvidenceLabel

SOLO = {"name": "Study Group Bot", "context": "personal", "is_team": False, "team_size": None}
TEAM = {"name": "Course Planner API", "context": "course", "is_team": True, "team_size": 3}


@pytest.fixture
def app():
    return create_app(SETTINGS, index=MemoryIndex())


def client_for(app, user_id: str | None) -> TestClient:
    client = TestClient(app)
    if user_id is not None:
        assert client.post("/api/login", json={"user_id": user_id, "password": PASSWORD}).is_success
    return client


@pytest.fixture
def riley(app) -> TestClient:
    return client_for(app, "riley")


@pytest.fixture
def jordan(app) -> TestClient:
    return client_for(app, "jordan")


def create(client: TestClient, body: dict[str, Any] = TEAM) -> str:
    response = client.post("/api/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()["project_id"]


def detail(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}")
    assert response.status_code == 200, response.text
    return response.json()


def add_part(client: TestClient, project_id: str, text: str) -> str:
    response = client.post(f"/api/projects/{project_id}/contributions", json={"text": text})
    assert response.status_code == 201, response.text
    return response.json()["contribution_id"]


def store(app, **values: Any) -> None:
    """A document version, as an upload would store it."""
    with app.state.sessions.begin() as db:
        db.add(DocumentVersion(**values))


# ---------------------------------------------------------------- projects


def test_a_new_student_has_no_projects(riley: TestClient):
    assert riley.get("/api/projects").json() == []


def test_a_created_project_is_listed_with_what_the_frontend_reads(riley: TestClient):
    response = riley.post("/api/projects", json=TEAM)
    assert response.status_code == 201
    summary = response.json()
    assert summary == {
        "project_id": summary["project_id"],
        "name": "Course Planner API",
        "context": "course",
        "is_team": True,
        "team_size": 3,
        "origin": "upload",
        "readme_sections_found": None,
        "unmarked_contributions": 0,
    }
    solo_id = create(riley, {**SOLO, "team_size": 7})  # a solo project has no team size
    listed = riley.get("/api/projects").json()
    assert [p["project_id"] for p in listed] == [summary["project_id"], solo_id]
    assert listed[1]["team_size"] is None


def test_a_new_project_opens_empty(riley: TestClient):
    project = detail(riley, create(riley))
    assert project["name"] == "Course Planner API"
    assert project["documents"] == []
    assert project["contributions"] == []
    assert project["facts"] == []
    assert project["statement"] is None
    assert project["readme_checklist"] is None
    assert project["commit_history"] is None


def test_a_name_is_kept_on_one_line(riley: TestClient):
    project_id = create(riley, {**SOLO, "name": "  Raft\r\nKey-Value \t Store  "})
    assert detail(riley, project_id)["name"] == "Raft Key-Value Store"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "   "}, "A project needs a name."),
        ({"name": "x" * 201}, "Keep the name under 200 characters."),
        ({"team_size": None}, "A team has 2 to 50 people."),
        ({"team_size": 1}, "A team has 2 to 50 people."),
        ({"team_size": 51}, "A team has 2 to 50 people."),
    ],
)
def test_a_project_that_cannot_be_created_says_why(
    riley: TestClient, changes: dict[str, Any], message: str
):
    response = riley.post("/api/projects", json={**TEAM, **changes})
    assert response.status_code == 422
    assert response.json() == {"detail": message}
    assert riley.get("/api/projects").json() == []


def test_a_value_of_the_wrong_kind_is_refused(riley: TestClient):
    for changes in ({"context": "work"}, {"is_team": "maybe"}, {"team_size": "three"}):
        assert riley.post("/api/projects", json={**TEAM, **changes}).status_code == 422
    assert riley.post("/api/projects", json={"name": "Only a name"}).status_code == 422


def test_the_owner_is_the_session_never_the_request(riley: TestClient, jordan: TestClient):
    project_id = create(riley, {**TEAM, "student_id": "jordan"})
    assert [p["project_id"] for p in riley.get("/api/projects").json()] == [project_id]
    assert jordan.get("/api/projects?student_id=riley").json() == []


# ---------------------------------------------------------------- access


def test_another_students_project_looks_like_one_that_does_not_exist(
    riley: TestClient, jordan: TestClient
):
    project_id = create(riley)
    part_id = add_part(riley, project_id, "Enrollment endpoints")
    before = detail(riley, project_id)

    for other_id in (project_id, "p-000000000000"):
        answers = [
            jordan.get(f"/api/projects/{other_id}"),
            jordan.post(f"/api/projects/{other_id}/contributions", json={"text": "Mine now"}),
            jordan.put(
                f"/api/projects/{other_id}/contributions/{part_id}", json={"mark": "mine"}
            ),
            jordan.put(f"/api/projects/{other_id}/statement", json={"purpose": "Taken over"}),
        ]
        for response in answers:
            assert response.status_code == 404, response.request.url
            assert response.json() == {"detail": NOT_FOUND}

    assert detail(riley, project_id) == before


@pytest.mark.parametrize(("user_id", "status"), [(None, 401), ("morgan", 403)])
def test_only_a_student_reaches_the_project_library(
    app, riley: TestClient, user_id: str | None, status: int
):
    project_id = create(riley)
    part_id = add_part(riley, project_id, "Enrollment endpoints")
    client = client_for(app, user_id)
    answers = [
        client.get("/api/projects"),
        client.post("/api/projects", json=SOLO),
        client.get(f"/api/projects/{project_id}"),
        client.post(f"/api/projects/{project_id}/contributions", json={"text": "A part"}),
        client.put(f"/api/projects/{project_id}/contributions/{part_id}", json={"mark": "mine"}),
        client.put(f"/api/projects/{project_id}/statement", json={"purpose": "Mine"}),
    ]
    assert [r.status_code for r in answers] == [status] * len(answers)
    assert len(riley.get("/api/projects").json()) == 1


# ---------------------------------------------------------------- parts of a team project


def test_a_part_starts_unmarked_and_only_the_student_marks_it(riley: TestClient):
    project_id = create(riley)
    first = add_part(riley, project_id, "  Enrollment and\nwaitlist endpoints ")
    second = add_part(riley, project_id, "Database schema")
    assert detail(riley, project_id)["contributions"] == [
        {"contribution_id": first, "text": "Enrollment and waitlist endpoints", "mark": "unmarked"},
        {"contribution_id": second, "text": "Database schema", "mark": "unmarked"},
    ]
    assert riley.get("/api/projects").json()[0]["unmarked_contributions"] == 2

    response = riley.put(
        f"/api/projects/{project_id}/contributions/{first}", json={"mark": "mine"}
    )
    assert response.status_code == 204
    project = detail(riley, project_id)
    assert [c["mark"] for c in project["contributions"]] == ["mine", "unmarked"]
    assert project["unmarked_contributions"] == 1


def test_a_part_id_fits_the_pipelines_type(riley: TestClient):
    project_id = create(riley)
    add_part(riley, project_id, "Leader election")
    for part in detail(riley, project_id)["contributions"]:
        Contribution(**part)


@pytest.mark.parametrize("mark", ["unmarked", "theirs", "", None])
def test_a_mark_is_mine_shared_or_not_sure(riley: TestClient, mark: Any):
    project_id = create(riley)
    part_id = add_part(riley, project_id, "Leader election")
    response = riley.put(f"/api/projects/{project_id}/contributions/{part_id}", json={"mark": mark})
    assert response.status_code == 422
    assert detail(riley, project_id)["contributions"][0]["mark"] == "unmarked"


def test_a_part_is_reached_only_through_its_own_project(riley: TestClient):
    first, second = create(riley), create(riley, {**TEAM, "name": "Raft"})
    part_id = add_part(riley, first, "Leader election")
    for path in (f"{second}/contributions/{part_id}", f"{first}/contributions/c-000000000000"):
        response = riley.put(f"/api/projects/{path}", json={"mark": "mine"})
        assert response.status_code == 404
        assert response.json() == {"detail": "This part of the project no longer exists."}
    assert detail(riley, first)["contributions"][0]["mark"] == "unmarked"


def test_a_part_that_cannot_be_added_says_why(riley: TestClient):
    solo, team = create(riley, SOLO), create(riley)
    response = riley.post(f"/api/projects/{solo}/contributions", json={"text": "Everything"})
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "Only a team project is split into parts.",
    )
    for text, message in (
        (" \n ", "Say in a few words what the part is."),
        ("x" * 201, "Keep the part under 200 characters."),
    ):
        response = riley.post(f"/api/projects/{team}/contributions", json={"text": text})
        assert (response.status_code, response.json()["detail"]) == (422, message)
    assert detail(riley, team)["contributions"] == []


# ---------------------------------------------------------------- project statement

STATEMENT = {
    "purpose": "A Discord bot that schedules study sessions.",
    "did": "I wrote the whole bot in Python.",
    "tech": "Python, discord.py, SQLite",
    "results": "",
}


def statement_versions(app, project_id: str) -> list[DocumentVersion]:
    with app.state.sessions() as db:
        rows = db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.project_id == project_id)
            .order_by(DocumentVersion.version)
        )
        return list(rows)


def test_a_saved_statement_comes_back_and_becomes_a_document_the_pipeline_can_cite(
    app, riley: TestClient
):
    project_id = create(riley, SOLO)
    assert riley.put(f"/api/projects/{project_id}/statement", json=STATEMENT).status_code == 204

    project = detail(riley, project_id)
    assert project["statement"] == STATEMENT
    assert project["origin"] == "statement"
    assert project["documents"] == []  # the statement is shown as a form, not as a file

    [version] = statement_versions(app, project_id)
    assert (version.kind, version.status, version.version) == ("statement", "used", 1)
    assert "## What I did myself\n\nI wrote the whole bot in Python." in version.text
    assert "Results" not in version.text  # a blank answer is left out, never filled in
    passages = split_document(source_document(version, "riley"))
    assert passages
    assert all(p.evidence_label is EvidenceLabel.SELF_REPORTED for p in passages)


def test_only_a_changed_statement_is_a_new_version(app, riley: TestClient):
    project_id = create(riley, SOLO)
    path = f"/api/projects/{project_id}/statement"
    riley.put(path, json=STATEMENT)
    riley.put(path, json={**STATEMENT, "tech": "  Python, discord.py, SQLite  "})
    assert len(statement_versions(app, project_id)) == 1

    riley.put(path, json={**STATEMENT, "results": "Used by 3 class servers."})
    first, second = statement_versions(app, project_id)
    assert (first.version, second.version) == (1, 2)
    assert first.document_id == second.document_id
    assert "Used by 3 class servers." not in first.text  # the old version is not changed
    assert "Used by 3 class servers." in second.text


def test_a_statement_with_no_answers_is_no_statement(app, riley: TestClient):
    project_id = create(riley, SOLO)
    path = f"/api/projects/{project_id}/statement"
    riley.put(path, json=STATEMENT)
    assert riley.put(path, json={"purpose": "  ", "did": ""}).status_code == 204
    project = detail(riley, project_id)
    assert project["statement"] is None
    assert project["origin"] == "upload"


def test_a_cleared_statement_is_kept_for_old_citations_but_is_no_longer_evidence(
    app, riley: TestClient
):
    project_id = create(riley, SOLO)
    path = f"/api/projects/{project_id}/statement"
    riley.put(path, json=STATEMENT)
    riley.put(path, json={})

    [version] = statement_versions(app, project_id)
    assert version.status == "excluded"
    assert "I wrote the whole bot in Python." in version.text  # a plan that cites it still can
    with app.state.sessions() as db:
        assert [d.status for d in latest_documents(db, project_id)] == ["excluded"]

    # The same words again are the same version, in use again.
    riley.put(path, json=STATEMENT)
    [version] = statement_versions(app, project_id)
    assert (version.status, version.version) == ("used", 1)
    assert detail(riley, project_id)["statement"] == STATEMENT

    # Other words after a clear are a new version; the cleared one stays out.
    riley.put(path, json={})
    riley.put(path, json={"did": "I wrote the scheduler."})
    first, second = statement_versions(app, project_id)
    assert (first.status, second.status, second.version) == ("excluded", "used", 2)
    with app.state.sessions() as db:
        assert [d.version for d in latest_documents(db, project_id)] == [2]


def test_an_answer_that_is_too_long_is_not_saved(riley: TestClient):
    project_id = create(riley, SOLO)
    response = riley.put(f"/api/projects/{project_id}/statement", json={"did": "x" * 1001})
    assert response.status_code == 422
    assert response.json() == {"detail": "Keep each answer under 1000 characters."}
    assert detail(riley, project_id)["statement"] is None


# ---------------------------------------------------------------- stored documents


def test_a_project_shows_the_newest_version_of_each_file_and_the_facts_code_reads(
    app, riley: TestClient
):
    project_id = create(riley)
    common = {"project_id": project_id}
    store(app, **common, document_id="d-readme", version=1, path="README.md", kind="readme",
          status="used", text="# Course Planner\n\nAn API.\n")  # fmt: skip
    store(app, **common, document_id="d-req", version=1, path="requirements.txt",
          kind="manifest", status="manifest", text="flask==3.0.0\n")  # fmt: skip
    store(app, **common, document_id="d-req", version=2, path="requirements.txt",
          kind="manifest", status="manifest", text="fastapi==0.115.0\npytest==8.3.3\n")  # fmt: skip
    store(app, **common, document_id="d-report", version=1, path="final-report.pdf",
          kind="report", status="used", note="text PDF, 9 pages", text="Results.\n")  # fmt: skip
    store(app, **common, document_id="d-png", version=1, path="diagram.png", kind=None,
          status="excluded", note="Images are not read", text="")  # fmt: skip

    project = detail(riley, project_id)
    assert project["documents"] == [
        {"document_id": "d-readme", "path": "README.md", "kind": "readme", "version": 1,
         "status": "used", "note": None, "reason": None},
        {"document_id": "d-req", "path": "requirements.txt", "kind": "manifest", "version": 2,
         "status": "manifest", "note": None, "reason": None},
        {"document_id": "d-report", "path": "final-report.pdf", "kind": "report", "version": 1,
         "status": "used", "note": "text PDF, 9 pages", "reason": None},
        {"document_id": "d-png", "path": "diagram.png", "kind": None, "version": 1,
         "status": "excluded", "note": None, "reason": "Images are not read"},
    ]  # fmt: skip
    assert [(f["text"], f["evidence_label"]) for f in project["facts"]] == [
        ("requirements.txt, line 1, declares the dependency fastapi ==0.115.0", "code-observed"),
        ("requirements.txt, line 2, declares the dependency pytest ==8.3.3", "code-observed"),
    ]
    assert project["origin"] == "upload"


# ---------------------------------------------------------------- uploads

# Git may check the fixture out with Windows line ends.
README = (FIXTURES / "libraries/riley/course-planner/README.md").read_bytes()
README = README.replace(b"\r\n", b"\n")


def upload(client: TestClient, project_id: str, name: str, data: bytes):
    """An upload, and then the worker's turn (test_index.py has the steps in between)."""
    response = client.post(f"/api/projects/{project_id}/documents", files={"file": (name, data)})
    run_pending(client.app.state.sessions, client.app.state.indexer)  # type: ignore[attr-defined]
    return response


def test_an_uploaded_readme_is_used_and_its_sections_are_checked(riley: TestClient):
    project_id = create(riley)
    response = upload(riley, project_id, "README.md", README)
    assert response.status_code == 201
    info = response.json()
    assert info == {
        "document_id": info["document_id"],
        "path": "README.md",
        "kind": "readme",
        "version": 1,
        "status": "indexing",  # a job for the worker
        "note": None,
        "reason": None,
    }
    project = detail(riley, project_id)
    assert project["documents"] == [{**info, "status": "used"}]
    assert project["readme_checklist"] == dict.fromkeys(
        ("purpose", "role", "tech", "results", "run"), True
    )
    assert riley.get("/api/projects").json()[0]["readme_sections_found"] == 5


def test_a_dependency_file_is_read_for_facts_and_a_pdf_for_its_text(riley: TestClient):
    project_id = create(riley)
    manifest = upload(riley, project_id, "requirements.txt", b"fastapi==0.115.0\npytest==8.3.3\n")
    assert (manifest.json()["kind"], manifest.json()["status"]) == ("manifest", "manifest")
    report = upload(riley, project_id, "final-report.pdf", make_pdf("Leader election.", "Results."))
    assert (report.json()["kind"], report.json()["note"]) == ("report", "text PDF, 2 pages")

    project = detail(riley, project_id)
    assert [f["text"] for f in project["facts"]] == [
        "requirements.txt, line 1, declares the dependency fastapi ==0.115.0",
        "requirements.txt, line 2, declares the dependency pytest ==8.3.3",
    ]
    assert project["readme_checklist"] is None  # there is no README
    assert project["readme_sections_found"] is None


def test_the_same_path_again_is_a_new_version_only_when_the_text_changed(app, riley: TestClient):
    project_id = create(riley)
    first = upload(riley, project_id, "README.md", README)
    again = upload(riley, project_id, "README.md", README.replace(b"\n", b"\r\n"))
    assert again.status_code == 200  # nothing new was stored
    assert again.json() == {**first.json(), "status": "used"}

    changed = upload(riley, project_id, "README.md", README + b"\n## Future work\n\nMore tests.\n")
    assert changed.status_code == 201
    assert changed.json()["version"] == 2
    assert changed.json()["document_id"] == first.json()["document_id"]
    assert detail(riley, project_id)["documents"] == [{**changed.json(), "status": "used"}]

    old, new = statement_versions(app, project_id)  # every version of the project
    assert old.text == README.decode()  # the old version is kept as it was
    assert new.text.endswith("More tests.\n")


def test_a_refused_upload_says_why_and_stores_nothing(riley: TestClient):
    project_id = create(riley)
    upload(riley, project_id, "README.md", README)
    before = detail(riley, project_id)
    refused = [
        ("diagram.png", b"\x89PNG", 422, "diagram.png cannot be read."),
        ("README.md", b"", 422, "README.md is empty."),
        ("README.md", "Résumé".encode("latin-1"), 422, "README.md is not text in UTF-8."),
        ("scan.pdf", make_pdf(""), 422, "scan.pdf has no text that can be read."),
        ("notes.md", b"x" * (5 * 1024 * 1024 + 1), 413, "notes.md is larger than 5 MB."),
    ]
    for name, data, status, message in refused:
        response = upload(riley, project_id, name, data)
        assert response.status_code == status, name
        assert response.json()["detail"].startswith(message)
    assert riley.post(f"/api/projects/{project_id}/documents").status_code == 422  # no file
    assert detail(riley, project_id) == before


def test_an_upload_reaches_only_the_students_own_project(
    app, riley: TestClient, jordan: TestClient
):
    project_id = create(riley)
    for other_id in (project_id, "p-000000000000"):
        response = upload(jordan, other_id, "README.md", README)
        assert (response.status_code, response.json()) == (404, {"detail": NOT_FOUND})
    assert upload(client_for(app, "morgan"), project_id, "README.md", README).status_code == 403
    assert upload(client_for(app, None), project_id, "README.md", README).status_code == 401
    assert detail(riley, project_id)["documents"] == []


def test_the_pipeline_can_cite_an_uploaded_file(app, riley: TestClient):
    project_id = create(riley)
    upload(riley, project_id, "README.md", README)
    [version] = statement_versions(app, project_id)
    passages = split_document(source_document(version, "riley"))
    assert len(passages) > 3
    assert {(p.student_id, p.project_id) for p in passages} == {("riley", project_id)}
    assert all(version.text[p.start_char : p.end_char] == p.text for p in passages)
