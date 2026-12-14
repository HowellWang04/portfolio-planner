"""Splitting documents, reading manifests and loading a library."""

import json

import pytest
from conftest import make_document, make_project
from pydantic import ValidationError

from portfolio_ai.chunking import split_document
from portfolio_ai.domain import ContributionMark, EvidenceLabel, FactKind
from portfolio_ai.errors import InputError
from portfolio_ai.facts import find_version_conflicts, parse_facts, related_facts
from portfolio_ai.library import load_library, statement_document

# ---------------------------------------------------------------- passages


def test_every_passage_is_an_exact_slice_of_its_snapshot(riley, jordan):
    for library in (riley, jordan):
        documents = {d.snapshot_id: d for p in library.projects for d in p.documents}
        passages = library.passages()
        assert passages
        for p in passages:
            document = documents[f"{p.document_id}@v{p.document_version}"]
            assert document.text[p.start_char : p.end_char] == p.text
            assert document.text.count("\n", 0, p.start_char) + 1 == p.start_line
        assert len({p.source_id for p in passages}) == len(passages)


def test_sections_come_from_headings_and_passages_do_not_cross_them():
    document = make_document(
        "# Title\n\nIntro text.\n\n## My role\n\nI wrote it.\n\n### Detail\n\nMore."
    )
    assert [(p.section, p.text) for p in split_document(document)] == [
        ("Title", "Intro text."),
        ("My role", "I wrote it."),
        ("My role > Detail", "More."),
    ]


def test_headings_inside_code_fences_are_text():
    document = make_document("# Title\n\n```\n# not a heading\ncode here\n```\n\nAfter the code.")
    passages = split_document(document)
    assert [p.section for p in passages] == ["Title"]
    assert "# not a heading" in passages[0].text


def test_pages_follow_form_feeds_and_numbered_headings_become_sections():
    document = make_document(
        "Report\n\fOverview text here.\n\f2. Results\n\nWe ran it.\n",
        path="report.pdf",
        kind="report",
    )
    assert [(p.page, p.section, p.text) for p in split_document(document)] == [
        (1, "", "Report"),
        (2, "", "Overview text here."),
        (3, "Results", "We ran it."),
    ]


def test_long_paragraphs_are_split_without_losing_text():
    sentence = "This sentence has a few words in it. "
    document = make_document(sentence * 100)
    passages = split_document(document, max_chars=300)
    assert len(passages) > 5
    assert all(len(p.text) <= 300 for p in passages)
    joined = " ".join(p.text for p in passages)
    assert joined.split() == (sentence * 100).split()


def test_one_very_long_word_still_ends():
    passages = split_document(make_document("x" * 1000), max_chars=300)
    assert "".join(p.text for p in passages) == "x" * 1000


def test_empty_documents_and_rules_give_no_passages():
    assert split_document(make_document("\n\n---\n\n***\n")) == []


def test_source_ids_are_stable_and_include_the_version():
    first = [p.source_id for p in split_document(make_document("One text.\n"))]
    again = [p.source_id for p in split_document(make_document("One text.\n"))]
    newer = [p.source_id for p in split_document(make_document("One text.\n", version=2))]
    assert first == again == ["doc@v1#01"]
    assert newer == ["doc@v2#01"]


def test_manifests_are_never_split_into_passages():
    assert (
        split_document(make_document("fastapi==1", kind="manifest", path="requirements.txt")) == []
    )


def test_passages_are_always_self_reported(riley):
    assert {p.evidence_label for p in riley.passages()} == {EvidenceLabel.SELF_REPORTED}


# ---------------------------------------------------------------- facts


def facts_of(path, text):
    return [
        (f.kind, f.name, f.version_spec, f.line)
        for f in parse_facts(make_document(text, kind="manifest", path=path))
    ]


def test_requirements_txt():
    text = (
        "# comment\nfastapi==0.115.0\nuvicorn[standard] >= 0.30, < 1\n"
        "-r other.txt\ngit+https://x/y\n"
    )
    assert facts_of("requirements.txt", text) == [
        (FactKind.DEPENDENCY, "fastapi", "==0.115.0", 2),
        (FactKind.DEPENDENCY, "uvicorn", ">=0.30,<1", 3),
    ]


def test_package_json_with_dev_dependencies():
    text = (
        '{\n "dependencies": {\n  "react": "^18.3.1"\n },\n'
        ' "devDependencies": {\n  "vite": "5.0.0"\n }\n}'
    )
    assert facts_of("web/package.json", text) == [
        (FactKind.DEPENDENCY, "react", "^18.3.1", 3),
        (FactKind.DEPENDENCY, "vite", "5.0.0", 6),
    ]


def test_go_mod():
    text = "module x\n\ngo 1.22\n\nrequire (\n\tgithub.com/a/b v1.2.3\n)\n"
    assert facts_of("go.mod", text) == [
        (FactKind.RUNTIME, "Go", "1.22", 3),
        (FactKind.DEPENDENCY, "github.com/a/b", "v1.2.3", 6),
    ]


def test_pyproject():
    text = '[project]\nrequires-python = ">=3.11"\ndependencies = ["httpx>=0.27"]\n'
    assert facts_of("pyproject.toml", text) == [
        (FactKind.RUNTIME, "Python", ">=3.11", 2),
        (FactKind.DEPENDENCY, "httpx", ">=0.27", 3),
    ]


def test_compose_services_but_not_their_settings():
    text = (
        "services:\n  web:\n    image: x\n    ports:\n      - '80'\n"
        "  api:\n    build: .\nvolumes:\n  data:\n"
    )
    assert facts_of("docker-compose.yml", text) == [
        (FactKind.SERVICE, "web", "", 2),
        (FactKind.SERVICE, "api", "", 6),
    ]


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("package.json", "{not json"),
        ("package.json", "[1, 2]"),
        ("package.json", '{"dependencies": ["react"]}'),
        ("pyproject.toml", "not = = toml"),
        ("pyproject.toml", "project = 3"),
        ("docker-compose.yml", "services: {web: {image: x}}"),
        ("package.json", "9" * 6000),
        ("package.json", "[" * 100_000),
        ("pyproject.toml", "a = " + "9" * 6000),
        ("pyproject.toml", "a = " + "[" * 100_000),
        ("Cargo.toml", "[dependencies]\nserde = '1'"),
        ("requirements.txt", ""),
    ],
)
def test_malformed_or_unknown_manifests_give_no_facts(path, text):
    assert facts_of(path, text) == []


def test_fact_names_cannot_carry_markup():
    text = '{"dependencies": {"<b>x</b>": "1", "ok": "<script>"}}'
    assert [(f[1], f[2]) for f in facts_of("package.json", text)] == [("ok", "")]


def test_facts_are_code_observed_and_worded_by_code():
    fact = parse_facts(make_document("pytest==8.3.3\n", kind="manifest", path="requirements.txt"))[
        0
    ]
    assert fact.evidence_label is EvidenceLabel.CODE_OBSERVED
    assert fact.statement == "requirements.txt, line 1, declares the dependency pytest ==8.3.3"
    assert fact.fact_id == "doc@v1!pytest"


def test_narrative_documents_never_give_facts():
    assert (
        parse_facts(make_document("fastapi==0.115.0\n", kind="readme", path="requirements.txt"))
        == []
    )


def test_related_facts_are_clues_for_a_requirement(riley):
    from conftest import make_requirement

    facts = riley.facts()
    sql = related_facts(make_requirement("R1", "Work with SQL databases"), facts)
    assert [f.name for f in sql] == ["sqlalchemy", "pymysql"]
    docker = related_facts(make_requirement("R2", "Package services with Docker"), facts)
    assert [f.name for f in docker] == ["web", "api"]
    assert [f.name for f in related_facts(make_requirement("R3", "Programming in Go"), facts)] == [
        "Go"
    ]
    assert related_facts(make_requirement("R4", "Be ready to go"), facts) == []


# ---------------------------------------------------------------- version conflicts


def conflicts(readme, path, manifest):
    project = make_project(
        make_document(readme, document_id="readme"),
        make_document(manifest, document_id="manifest", kind="manifest", path=path),
    )
    facts = [f for d in project.documents for f in parse_facts(d)]
    return [(c.name, c.stated) for c in find_version_conflicts(project, facts)]


@pytest.mark.parametrize(
    ("readme", "path", "manifest", "expected"),
    [
        ("Uses FastAPI 0.95.", "requirements.txt", "fastapi==0.115.0", [("fastapi", "0.95")]),
        ("Uses FastAPI 0.115.", "requirements.txt", "fastapi==0.115.0", []),
        ("Uses FastAPI.", "requirements.txt", "fastapi==0.115.0", []),
        ("Uses Flask 3.0.", "requirements.txt", "fastapi==0.115.0", []),  # absence is no conflict
        (
            "Built with React 17.",
            "package.json",
            '{"dependencies":{"react":"^18.3.1"}}',
            [("react", "17")],
        ),
        (
            "Built with React 18 and Vite.",
            "package.json",
            '{"dependencies":{"react":"^18.3.1"}}',
            [],
        ),
        (
            "Python 3.9 service",
            "pyproject.toml",
            '[project]\nrequires-python=">=3.11"',
            [("Python", "3.9")],
        ),
        ("Python 3.12 service", "pyproject.toml", '[project]\nrequires-python=">=3.11"', []),
        ("There are pytest 42 tests", "requirements.txt", "pytest==8.3.3", []),
        ("Uses FastAPI 0.95.", "requirements.txt", "fastapi<1", []),  # not comparable
    ],
)
def test_version_conflicts(readme, path, manifest, expected):
    assert conflicts(readme, path, manifest) == expected


# ---------------------------------------------------------------- library


def test_absurdly_long_versions_do_not_crash():
    digits = "9" * 6000
    assert conflicts(f"Uses FastAPI {digits}.{digits}.", "requirements.txt", "fastapi==1.0") == []


def test_statement_leaves_out_blank_answers():
    document = statement_document(
        document_id="s",
        student_id="alex",
        project_id="p",
        project_name="Bot",
        answers={"What it does": "Schedules sessions.", "Results": "   "},
    )
    assert "Schedules sessions." in document.text
    assert "Results" not in document.text
    assert split_document(document)[0].evidence_label is EvidenceLabel.SELF_REPORTED


def test_library_loads_projects_and_marks(riley):
    marks = {c.contribution_id: c.mark for c in riley.project("course-planner").contributions}
    assert marks["cp-endpoints"] is ContributionMark.MINE
    assert marks["cp-cache"] is ContributionMark.NOT_SURE
    assert not riley.project("dorm-energy").has_own_part
    assert riley.project("bike-rack-map").has_own_part


def write_library(tmp_path, documents, **changes):
    project = {"project_id": "p", "name": "P", "is_team": False, "documents": documents, **changes}
    (tmp_path / "library.json").write_text(json.dumps({"student_id": "s", "projects": [project]}))
    return tmp_path


def test_files_outside_the_library_are_refused(tmp_path):
    (tmp_path / "secret.txt").write_text("not yours")
    folder = tmp_path / "lib"
    folder.mkdir()
    doc = {"document_id": "d", "kind": "readme", "path": "README.md", "file": "../secret.txt"}
    with pytest.raises(InputError, match="outside the library"):
        load_library(write_library(folder, [doc]))


@pytest.mark.parametrize(
    ("documents", "changes"),
    [
        ([{"document_id": "d", "kind": "novel", "path": "a", "file": "a.md"}], {}),
        ([{"kind": "readme", "path": "a", "file": "a.md"}], {}),
        ([{"document_id": "bad id!", "kind": "readme", "path": "a", "file": "a.md"}], {}),
        ([], {"project_id": "has spaces"}),
        ([], {"contributions": [{"contribution_id": "c", "text": "x", "mark": "all mine"}]}),
    ],
)
def test_invalid_library_data_is_an_input_error(tmp_path, documents, changes):
    (tmp_path / "a.md").write_text("text")
    with pytest.raises(InputError):
        load_library(write_library(tmp_path, documents, **changes))


def test_missing_and_oversized_and_binary_files_are_input_errors(tmp_path):
    doc = {"document_id": "d", "kind": "readme", "path": "a", "file": "a.md"}
    with pytest.raises(InputError, match="does not exist"):
        load_library(write_library(tmp_path, [doc]))
    (tmp_path / "a.md").write_bytes(b"\xff\xfe\x00binary")
    with pytest.raises(InputError, match="not UTF-8"):
        load_library(write_library(tmp_path, [doc]))
    (tmp_path / "a.md").write_text("x" * 900_000)
    with pytest.raises(InputError, match="larger than"):
        load_library(write_library(tmp_path, [doc]))


def test_a_document_cannot_claim_another_owner():
    with pytest.raises(ValidationError):
        make_project(make_document("text", student_id="someone-else"))
