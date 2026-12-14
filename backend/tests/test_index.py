"""The passage index, and how a stored document gets into it and out of it.

The tests of the index run on an index in memory. With TEST_CHROMA_HOST set (CI sets it to a
Chroma service) they run on Chroma as well, because the scope is Chroma's `where` filter there
and its scores are distances that the application turns into similarities.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator, Sequence
from typing import Any

import chromadb
import pytest
from conftest import FIXTURES, make_document
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_app_auth import PASSWORD, SETTINGS

from app.index import ChromaIndex, IndexUnavailableError, PassageStore, collection_name
from app.indexing import FAILED
from app.main import create_app
from app.models import DocumentVersion
from app.settings import AppSettings
from app.worker import run_pending
from portfolio_ai.chunking import split_document
from portfolio_ai.config import Settings
from portfolio_ai.domain import Passage
from portfolio_ai.errors import ModelUnavailableError
from portfolio_ai.library import ProjectLibrary
from portfolio_ai.providers import build_embedder
from portfolio_ai.retrieval import InMemoryPassageIndex, RetrievalScope, build_index, embedding_text

CHROMA_HOST = os.environ.get("TEST_CHROMA_HOST", "")
CHROMA_PORT = int(os.environ.get("TEST_CHROMA_PORT", "8000"))
ALEX = RetrievalScope("alex", frozenset({"proj"}))


class MemoryIndex(InMemoryPassageIndex):
    """The pipeline's own index with the two changes the application makes to an index."""

    def put(self, passages: Sequence[Passage], vectors: Sequence[Sequence[float]]) -> None:
        ids = {p.source_id for p in passages}
        self._entries = [e for e in self._entries if e[0].source_id not in ids]
        self.add(passages, vectors)

    def remove(self, document_id: str) -> None:
        self._entries = [e for e in self._entries if e[0].document_id != document_id]


@pytest.fixture(params=["memory", "chroma"])
def index(request: pytest.FixtureRequest) -> Iterator[PassageStore]:
    if request.param == "memory":
        yield MemoryIndex()
        return
    if not CHROMA_HOST:
        pytest.skip("set TEST_CHROMA_HOST to run this on a Chroma server")
    name = f"test-{uuid.uuid4().hex}"
    yield ChromaIndex(CHROMA_HOST, CHROMA_PORT, name)
    chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT).delete_collection(name)


def passage(text: str, *, student="alex", project="proj", document="doc", version=1) -> Passage:
    return split_document(
        make_document(
            text, student_id=student, project_id=project, document_id=document, version=version
        )
    )[0]


def fill(index: PassageStore, *pairs: tuple[Passage, list[float]]) -> None:
    index.put([p for p, _ in pairs], [v for _, v in pairs])


def search(index: PassageStore, vector=(1.0, 0.0), scope=ALEX, top_k=3) -> list[str]:
    return [hit.passage.source_id for hit in index.search(list(vector), scope, top_k=top_k)]


# ---------------------------------------------------------------- the scope


def test_a_perfect_match_from_another_student_is_never_returned(index: PassageStore):
    fill(
        index,
        (passage("Theirs, identical.", student="sam", document="sam-doc"), [1.0, 0.0]),
        (passage("Mine, weaker.", document="my-doc"), [0.8, 0.6]),
    )
    assert search(index) == ["my-doc@v1#01"]
    assert search(index, scope=RetrievalScope("sam", frozenset({"proj"}))) == ["sam-doc@v1#01"]


def test_another_student_with_the_same_project_id_is_kept_out(index: PassageStore):
    fill(index, (passage("Theirs.", student="sam", document="sam-doc"), [1.0, 0.0]))
    assert search(index) == []


def test_projects_outside_the_request_are_kept_out(index: PassageStore):
    fill(
        index,
        (passage("Other project.", project="other", document="o"), [1.0, 0.0]),
        (passage("This project.", document="t"), [0.9, 0.1]),
    )
    assert search(index) == ["t@v1#01"]
    both = RetrievalScope("alex", frozenset({"proj", "other"}))
    assert search(index, scope=both) == ["o@v1#01", "t@v1#01"]


def test_foreign_passages_do_not_use_up_the_top_k(index: PassageStore):
    foreign = [
        (passage(f"Foreign {i}.", student="sam", document=f"s{i}"), [1.0, 0.0]) for i in range(10)
    ]
    fill(index, *foreign, (passage("Mine.", document="m"), [0.5, 0.5]))
    assert search(index, top_k=1) == ["m@v1#01"]


# ---------------------------------------------------------------- order, scores, changes


def test_the_best_matches_come_first_with_their_similarity(index: PassageStore):
    fill(
        index,
        (passage("Far.", document="far"), [0.0, 1.0]),
        (passage("Near.", document="near"), [1.0, 0.0]),
        (passage("Middle.", document="mid"), [3.0, 4.0]),  # the length of a vector is ignored
    )
    hits = index.search([2.0, 0.0], ALEX, top_k=3)
    assert [h.passage.source_id for h in hits] == ["near@v1#01", "mid@v1#01", "far@v1#01"]
    assert [h.score for h in hits] == pytest.approx([1.0, 0.6, 0.0], abs=1e-4)
    assert search(index, top_k=1) == ["near@v1#01"]


def test_a_passage_comes_back_exactly_as_it_was_stored(index: PassageStore):
    text = "Intro.\n\f# Results\n\nCut the load time by 40 %. 学生 🙂\n"
    stored = split_document(make_document(text, kind="report"))
    index.put(stored, [[1.0, float(i)] for i in range(len(stored))])
    found = [hit.passage for hit in index.search([1.0, 0.0], ALEX, top_k=10)]
    assert sorted(found, key=lambda p: p.source_id) == stored
    assert {p.page for p in found} == {1, 2}


def test_an_empty_index_has_no_matches(index: PassageStore):
    assert search(index) == []


def test_the_same_passage_again_replaces_it(index: PassageStore):
    fill(index, (passage("Text here."), [0.0, 1.0]))
    fill(index, (passage("Text here."), [1.0, 0.0]))
    [hit] = index.search([1.0, 0.0], ALEX, top_k=3)
    assert hit.score == pytest.approx(1.0, abs=1e-4)


def test_removing_a_document_removes_every_version_of_it_and_nothing_else(index: PassageStore):
    fill(
        index,
        (passage("Old words.", document="a", version=1), [1.0, 0.0]),
        (passage("New words.", document="a", version=2), [1.0, 0.1]),
        (passage("Another file.", document="b"), [0.5, 0.5]),
    )
    index.remove("a")
    assert search(index) == ["b@v1#01"]
    index.remove("a")  # nothing left to remove is not an error


def test_it_ranks_a_library_as_the_pipelines_own_index_does(
    index: PassageStore, riley: ProjectLibrary
):
    embedder = build_embedder(SETTINGS.ai)
    names = {p.project_id: p.name for p in riley.projects}
    passages = riley.passages()
    texts = [embedding_text(p, names[p.project_id]) for p in passages]
    index.put(passages, embedder.embed_documents(texts))
    expected = build_index(passages, names, embedder)
    scope = RetrievalScope("riley", frozenset(names))
    for query in embedder.embed_queries(["Python REST APIs", "Deployed with Docker", "SQL"]):
        mine = index.search(query, scope, top_k=5)
        theirs = expected.search(query, scope, top_k=5)
        assert [h.score for h in mine] == pytest.approx([h.score for h in theirs], abs=2e-4)
        # Equal scores may be cut off differently at the end, so compare the clear winners.
        clear = [h.passage.source_id for h in theirs if h.score > theirs[-1].score + 1e-3]
        assert [h.passage.source_id for h in mine][: len(clear)] == clear


def test_chroma_that_cannot_be_reached_is_an_error_the_endpoints_know():
    unreachable = ChromaIndex("127.0.0.1", 9, "passages")  # nothing listens on port 9
    with pytest.raises(IndexUnavailableError, match="Search is not available") as caught:
        unreachable.search([1.0, 0.0], ALEX, top_k=3)
    assert isinstance(caught.value, ModelUnavailableError)  # 504 in error_response()
    assert "127.0.0.1:9" in caught.value.detail  # for the log, never for the browser
    with pytest.raises(IndexUnavailableError):
        unreachable.remove("doc")


def test_each_embedding_model_and_size_has_its_own_collection():
    vertex = {"MODEL_PROVIDER": "vertex", "EMBEDDING_MODEL": "gemini-embedding-001"}
    names = {
        collection_name(Settings.from_env({**vertex, "EMBEDDING_DIMENSIONS": "768"})),
        collection_name(Settings.from_env(vertex)),
        collection_name(Settings.from_env({**vertex, "EMBEDDING_MODEL": "text/embedding 005"})),
        # The offline stand-in has vectors of its own, whatever the settings name.
        collection_name(
            Settings.from_env({**vertex, "MODEL_PROVIDER": "mock", "EMBEDDING_DIMENSIONS": "768"})
        ),
    }
    assert names == {
        "passages-gemini-embedding-001-768",
        "passages-gemini-embedding-001-full",
        "passages-text-embedding-005-full",
        "passages-offline",
    }


# ---------------------------------------------------------------- settings

ENV = {
    "SESSION_SECRET": "k" * 32,
    "DEMO_PASSWORD": "pw",
    "MYSQL_HOST": "db.example",
    "MYSQL_PASSWORD": "x",
    "CHROMA_HOST": "chroma.example",
}


def test_the_address_of_chroma_and_the_model_settings_come_from_the_environment():
    settings = AppSettings.from_env({**ENV, "MODEL_PROVIDER": "mock"})
    assert (settings.chroma_host, settings.chroma_port) == ("chroma.example", 8000)
    assert settings.ai.provider == "mock"
    assert AppSettings.from_env({**ENV, "CHROMA_PORT": "8100"}).chroma_port == 8100
    assert AppSettings.from_env(ENV).ai.provider == "vertex"  # never the stand-in by default


@pytest.mark.parametrize(
    ("changes", "message"),
    [({"CHROMA_HOST": ""}, "CHROMA_HOST"), ({"CHROMA_PORT": "8000/x"}, "CHROMA_PORT")],
)
def test_the_application_does_not_start_without_the_address_of_chroma(
    changes: dict[str, str], message: str
):
    with pytest.raises(RuntimeError, match=message):
        AppSettings.from_env({**ENV, **changes})


def test_the_application_starts_while_chroma_is_down():
    app = create_app(SETTINGS)  # these settings name a host that does not exist
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/login", json={"user_id": "riley", "password": PASSWORD}).is_success


# ---------------------------------------------------------------- from an upload to a search

README = (FIXTURES / "libraries/riley/course-planner/README.md").read_bytes()
README = README.replace(b"\r\n", b"\n")
SOLO = {"name": "Study Group Bot", "context": "personal", "is_team": False, "team_size": None}


class Uploads:
    """One application, its index, and a signed-in student."""

    def __init__(self, index: PassageStore, user_id: str = "riley") -> None:
        self.index = index
        self.app = create_app(SETTINGS, index=index)
        self.client = self.sign_in(user_id)
        self.project_id = self.client.post("/api/projects", json=SOLO).json()["project_id"]
        self.embedder = build_embedder(SETTINGS.ai)

    def sign_in(self, user_id: str) -> TestClient:
        client = TestClient(self.app)
        assert client.post("/api/login", json={"user_id": user_id, "password": PASSWORD}).is_success
        return client

    def upload(self, name: str, data: bytes, *, work: bool = True) -> dict[str, Any]:
        """An upload and, unless `work` is False, the worker's turn after it."""
        response = self.client.post(
            f"/api/projects/{self.project_id}/documents", files={"file": (name, data)}
        )
        assert response.status_code in (200, 201), response.text
        if work:
            self.work()
        return response.json()

    def work(self) -> int:
        return run_pending(self.app.state.sessions, self.app.state.indexer)

    def documents(self) -> list[dict[str, Any]]:
        return self.client.get(f"/api/projects/{self.project_id}").json()["documents"]

    def statement(self, **answers: str) -> int:
        path = f"/api/projects/{self.project_id}/statement"
        return self.client.put(path, json=answers).status_code

    def versions(self) -> list[DocumentVersion]:
        with self.app.state.sessions() as db:
            return list(db.scalars(select(DocumentVersion).order_by(DocumentVersion.id)))

    def found(self, words: str, student_id: str = "riley", project_id: str = "") -> list[Passage]:
        [vector] = self.embedder.embed_queries([words])
        scope = RetrievalScope(student_id, frozenset({project_id or self.project_id}))
        return [hit.passage for hit in self.index.search(vector, scope, top_k=5) if hit.score > 0]


@pytest.fixture
def uploads(index: PassageStore) -> Uploads:
    return Uploads(index)


def test_an_uploaded_file_is_a_job_for_the_worker_and_can_then_be_searched(uploads: Uploads):
    info = uploads.upload("README.md", README, work=False)
    assert info["status"] == "indexing"  # the answer does not wait for the embedding model
    assert uploads.documents() == [info]
    assert uploads.found("course planner prerequisites") == []

    assert uploads.work() == 1
    assert uploads.documents() == [{**info, "status": "used"}]
    assert uploads.work() == 0  # nothing is waiting any more

    found = uploads.found("course planner prerequisites")
    assert found
    [version] = uploads.versions()
    assert {(p.document_id, p.document_version) for p in found} == {(version.document_id, 1)}
    assert all(version.text[p.start_char : p.end_char] == p.text for p in found)  # citable


def test_another_student_cannot_search_an_uploaded_file(uploads: Uploads):
    uploads.upload("README.md", README)
    assert uploads.found("course planner prerequisites")
    assert uploads.found("course planner prerequisites", student_id="jordan") == []
    # Not even with a project of their own that has the same words in it.
    jordan = uploads.sign_in("jordan")
    theirs = jordan.post("/api/projects", json=SOLO).json()["project_id"]
    jordan.post(f"/api/projects/{theirs}/documents", files={"file": ("README.md", README)})
    assert uploads.work() == 1
    mine = uploads.found("course planner prerequisites")
    assert {p.student_id for p in mine} == {"riley"}
    theirs_found = uploads.found("course planner prerequisites", "jordan", theirs)
    assert {(p.student_id, p.project_id) for p in theirs_found} == {("jordan", theirs)}


def test_a_new_version_takes_the_place_of_the_old_one_in_the_index(uploads: Uploads):
    uploads.upload("notes.md", b"# Notes\n\nThe scheduler uses Redis queues.\n")
    assert uploads.found("Redis queues")
    uploads.upload("notes.md", b"# Notes\n\nThe scheduler uses Postgres advisory locks.\n")
    assert uploads.found("Redis queues") == []
    assert {p.document_version for p in uploads.found("Postgres advisory locks")} == {2}
    assert [v.status for v in uploads.versions()] == ["used", "used"]  # the old text is kept


def test_two_versions_that_wait_together_leave_only_the_newer_one_in_the_index(uploads: Uploads):
    uploads.upload("notes.md", b"# Notes\n\nThe scheduler uses Redis queues.\n", work=False)
    uploads.upload("notes.md", b"# Notes\n\nIt uses Postgres advisory locks.\n", work=False)
    assert uploads.work() == 2
    assert uploads.found("Redis queues") == []
    assert {p.document_version for p in uploads.found("Postgres advisory locks")} == {2}
    assert [v.status for v in uploads.versions()] == ["used", "used"]


def test_a_dependency_file_is_never_indexed(uploads: Uploads):
    info = uploads.upload("requirements.txt", b"fastapi==0.115.0\n")
    assert info["status"] == "manifest"
    assert uploads.found("fastapi") == []


class BrokenOnce:
    """An index that cannot be reached until `working` is set."""

    def __init__(self, inner: PassageStore) -> None:
        self.inner = inner
        self.working = False

    def __getattr__(self, name: str) -> Any:
        if not self.working:
            raise IndexUnavailableError("Search is not available right now.", detail="down")
        return getattr(self.inner, name)


def test_a_file_that_could_not_be_indexed_says_so_and_the_same_upload_tries_again():
    index = BrokenOnce(MemoryIndex())
    uploads = Uploads(index)
    info = uploads.upload("final-report.md", b"# Report\n\nMeasured a 40 % shorter load time.\n")
    assert info["status"] == "indexing"
    [failed] = uploads.documents()
    assert (failed["status"], failed["reason"]) == ("failed", FAILED)
    assert len(uploads.versions()) == 1  # the file itself was saved

    index.working = True
    again = uploads.upload("final-report.md", b"# Report\n\nMeasured a 40 % shorter load time.\n")
    assert (again["status"], again["version"]) == ("indexing", 1)
    [document] = uploads.documents()
    assert (document["status"], document["reason"]) == ("used", None)
    assert uploads.found("shorter load time")


def test_a_job_that_a_stopped_worker_left_behind_is_done_by_the_next_one():
    index = MemoryIndex()
    uploads = Uploads(index)
    uploads.upload("notes.md", b"# Notes\n\nThe scheduler uses Redis queues.\n", work=False)

    # The backend and the worker are two processes with one database and one index.
    restarted = create_app(SETTINGS, index=index)
    assert [v.status for v in uploads.versions()] == ["indexing"]  # a restart loses no job
    assert run_pending(restarted.state.sessions, restarted.state.indexer) == 1
    assert [v.status for v in uploads.versions()] == ["used"]
    assert uploads.found("Redis queues")


def test_a_statement_can_be_searched_at_once_and_not_after_it_is_cleared(uploads: Uploads):
    assert uploads.statement(did="I wrote the reminder scheduler in Python.") == 204
    assert uploads.found("reminder scheduler")

    assert uploads.statement() == 204
    assert uploads.found("reminder scheduler") == []  # withdrawn words are no evidence
    assert [v.status for v in uploads.versions()] == ["excluded"]

    # The same words again are the same version, searchable again.
    assert uploads.statement(did="I wrote the reminder scheduler in Python.") == 204
    assert {p.document_version for p in uploads.found("reminder scheduler")} == {1}

    assert uploads.statement(did="I wrote the calendar export.") == 204
    assert uploads.found("reminder scheduler") == []
    assert {p.document_version for p in uploads.found("calendar export")} == {2}


def test_a_statement_is_not_saved_or_cleared_while_the_index_is_down():
    index = BrokenOnce(MemoryIndex())
    uploads = Uploads(index)
    path = f"/api/projects/{uploads.project_id}/statement"
    response = uploads.client.put(path, json={"did": "I wrote the reminder scheduler."})
    assert response.status_code == 503
    assert response.json() == {
        "detail": "The statement could not be saved right now. Nothing was changed. Try again."
    }
    assert uploads.versions() == []
    assert uploads.client.get(f"/api/projects/{uploads.project_id}").json()["statement"] is None

    index.working = True
    assert uploads.statement(did="I wrote the reminder scheduler.") == 204
    index.working = False
    assert uploads.statement() == 503  # it stays as it was, in the index too
    assert [v.status for v in uploads.versions()] == ["used"]
    index.working = True
    assert uploads.found("reminder scheduler")
