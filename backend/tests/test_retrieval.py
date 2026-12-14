"""Scope is enforced before ranking, and a score only makes a candidate, never a gap."""

import pytest
from conftest import ScriptedEmbedder, make_document, make_project, make_requirement

from portfolio_ai.chunking import split_document
from portfolio_ai.domain import RequirementStatus, RetrievedPassage
from portfolio_ai.errors import AccessDeniedError, InputError
from portfolio_ai.retrieval import (
    InMemoryPassageIndex,
    RetrievalScope,
    authorize_scope,
    build_index,
    retrieve_evidence,
)

ALEX = RetrievalScope("alex", frozenset({"proj"}))


def passage(text, *, student="alex", project="proj", document="doc"):
    return split_document(
        make_document(text, student_id=student, project_id=project, document_id=document)
    )[0]


def index_of(*pairs):
    index = InMemoryPassageIndex()
    index.add([p for p, _ in pairs], [v for _, v in pairs])
    return index


def search(index, vector=(1.0, 0.0), scope=ALEX, top_k=3):
    hits = index.search(list(vector), scope, top_k=top_k)
    return [h.passage.source_id for h in hits]


def test_a_perfect_match_from_another_student_is_never_returned():
    index = index_of(
        (passage("Theirs, identical.", student="sam", document="sam-doc"), [1.0, 0.0]),
        (passage("Mine, weaker.", document="my-doc"), [0.8, 0.6]),
    )
    assert search(index) == ["my-doc@v1#01"]


def test_another_student_with_the_same_project_id_is_kept_out():
    index = index_of((passage("Theirs.", student="sam", document="sam-doc"), [1.0, 0.0]))
    assert search(index) == []


def test_projects_outside_the_request_are_kept_out():
    index = index_of(
        (passage("Other project.", project="other", document="o"), [1.0, 0.0]),
        (passage("This project.", document="t"), [0.9, 0.1]),
    )
    assert search(index) == ["t@v1#01"]


def test_foreign_passages_do_not_use_up_the_top_k():
    foreign = [
        (passage(f"Foreign {i}.", student="sam", document=f"s{i}"), [1.0, 0.0]) for i in range(10)
    ]
    index = index_of(*foreign, (passage("Mine.", document="m"), [0.5, 0.5]))
    assert search(index, top_k=1) == ["m@v1#01"]


def test_order_and_limit():
    index = index_of(
        (passage("Far.", document="far"), [0.0, 1.0]),
        (passage("Near.", document="near"), [1.0, 0.1]),
        (passage("Middle.", document="mid"), [1.0, 1.0]),
    )
    assert search(index) == ["near@v1#01", "mid@v1#01", "far@v1#01"]
    assert search(index, top_k=1) == ["near@v1#01"]


def test_equal_scores_have_a_stable_order():
    index = index_of(
        (passage("Text B.", document="b"), [1.0, 0.0]),
        (passage("Text A.", document="a"), [2.0, 0.0]),
    )
    assert search(index) == ["a@v1#01", "b@v1#01"]


def test_vectors_of_different_sizes_are_an_error():
    index = index_of((passage("Text here."), [1.0, 0.0]))
    with pytest.raises(InputError, match="Index again"):
        search(index, vector=(1.0, 0.0, 0.0))


def test_zero_vectors_do_not_crash():
    index = index_of((passage("Text here."), [0.0, 0.0]))
    assert search(index) == ["doc@v1#01"]
    report = evidence_for([make_requirement("R1", "One")], index, ScriptedEmbedder([], [1.0, 0.0]))
    assert report.items[0].passages == ()  # nothing in common, so not even a weak match


# ---------------------------------------------------------------- authorization


OWNERS = {"a": "alex", "b": "alex", "x": "sam"}


def test_scope_comes_from_the_session():
    scope = authorize_scope(
        session_student_id="alex", requested_project_ids=["a", "b"], owners=OWNERS
    )
    assert scope == RetrievalScope("alex", frozenset({"a", "b"}))


@pytest.mark.parametrize("requested", [["x"], ["a", "x"], ["unknown"]])
def test_foreign_and_unknown_projects_get_the_same_refusal(requested):
    with pytest.raises(AccessDeniedError) as caught:
        authorize_scope(session_student_id="alex", requested_project_ids=requested, owners=OWNERS)
    assert caught.value.user_message == "You do not have access to one of these projects."


def test_there_is_no_scope_for_everything():
    with pytest.raises(InputError):
        authorize_scope(session_student_id="alex", requested_project_ids=[], owners=OWNERS)
    with pytest.raises(InputError):
        RetrievalScope("", frozenset({"a"}))


# ---------------------------------------------------------------- evidence


def evidence_for(requirements, index, embedder, scope=ALEX, **changes):
    values = {
        "top_k": 3,
        "always_keep": 1,
        "min_score": 0.5,
        "min_score_source": "test",
        "facts": (),
    }
    return retrieve_evidence(
        requirements, index=index, scope=scope, embedder=embedder, **{**values, **changes}
    )


def test_requirements_without_candidates_have_none_and_names_are_reported():
    embedder = ScriptedEmbedder([("Docker", [1.0, 0.0]), ("Kubernetes", [0.8, 0.6])], [0.0, 1.0])
    project = make_project(make_document("I packaged it with Docker."))
    index = build_index(split_document(project.documents[0]), {"proj": "P"}, embedder)
    report = evidence_for(
        [
            make_requirement("R1", "Use Docker"),
            make_requirement("R2", "Use Kubernetes"),
            make_requirement("R3", "Write a compiler"),
        ],
        index,
        embedder,
    )
    by_id = {i.requirement.requirement_id: i for i in report.items}
    assert len(by_id["R1"].passages) == 1
    assert by_id["R1"].unmentioned == ()
    assert len(by_id["R2"].passages) == 1
    assert by_id["R2"].unmentioned == ("Kubernetes",)
    assert by_id["R3"].passages == ()


def test_only_confirmed_requirements_are_searched():
    embedder = ScriptedEmbedder([], [1.0, 0.0])
    index = index_of((passage("Text here."), [1.0, 0.0]))
    report = evidence_for(
        [
            make_requirement("R1", "One"),
            make_requirement("R2", "Two", status=RequirementStatus.UNCONFIRMED),
            make_requirement("R3", "Three", status=RequirementStatus.NOT_APPLICABLE),
        ],
        index,
        embedder,
    )
    assert [i.requirement.requirement_id for i in report.items] == ["R1"]


def test_facts_from_outside_the_scope_are_not_shown(riley):
    embedder = ScriptedEmbedder([], [1.0, 0.0])
    report = evidence_for(
        [make_requirement("R1", "Work with SQL and Docker")],
        index_of(),
        embedder,
        scope=RetrievalScope("riley", frozenset({"bike-rack-map"})),
        facts=riley.facts(),
    )
    assert {f.project_id for f in report.items[0].related_facts} == {"bike-rack-map"}


def test_an_index_that_ignores_the_scope_is_stopped():
    class LeakyIndex:
        def search(self, vector, scope, *, top_k):
            return [RetrievedPassage(passage=passage("Theirs.", student="sam"), score=0.99)]

    with pytest.raises(AccessDeniedError, match="outside this request"):
        evidence_for(
            [make_requirement("R1", "One")], LeakyIndex(), ScriptedEmbedder([], [1.0, 0.0])
        )


# ---------------------------------------------------------------- the threshold is not a gate


class ScoredIndex:
    """Returns prepared scores, so that a test can repeat the ones of a real run."""

    def __init__(self, **scores):
        self._hits = [
            RetrievedPassage(
                passage=passage(f"Text of {document}.", document=document), score=score
            )
            for document, score in scores.items()
        ]

    def search(self, vector, scope, *, top_k):
        return self._hits[:top_k]


def candidates(index, **changes):
    values = {"top_k": 5, "always_keep": 3, "min_score": 0.603, **changes}
    report = evidence_for(
        [make_requirement("R1", "One")], index, ScriptedEmbedder([], [1.0, 0.0]), **values
    )
    return {h.passage.document_id: (h.score, h.weak) for h in report.items[0].passages}


@pytest.mark.parametrize("score", [0.591, 0.599])
def test_the_best_passage_is_a_candidate_below_the_threshold(score):
    """hold-01 and hold-02: these real matches ranked first and were reported as gaps."""
    assert candidates(ScoredIndex(right=score, other=0.572)) == {
        "right": (score, True),
        "other": (0.572, True),
    }


def test_only_the_best_passages_are_kept_without_a_strong_score():
    index = ScoredIndex(a=0.60, b=0.59, c=0.58, d=0.57, e=0.56)
    assert list(candidates(index)) == ["a", "b", "c"]
    assert list(candidates(index, always_keep=1)) == ["a"]


def test_strong_passages_are_kept_beyond_the_minimum_and_are_not_weak():
    index = ScoredIndex(a=0.70, b=0.69, c=0.68, d=0.67, e=0.50)
    found = candidates(index)
    assert list(found) == ["a", "b", "c", "d"]
    assert not any(weak for _, weak in found.values())


def test_a_score_on_the_threshold_is_strong():
    assert candidates(ScoredIndex(a=0.603)) == {"a": (0.603, False)}


def test_a_higher_threshold_never_removes_the_best_passages():
    index = ScoredIndex(a=0.70, b=0.69, c=0.68, d=0.67)
    for threshold in (0.0, 0.603, 0.69, 0.99):
        assert list(candidates(index, min_score=threshold))[:3] == ["a", "b", "c"]


def test_an_index_that_returns_hits_out_of_order_cannot_hide_the_best():
    assert list(candidates(ScoredIndex(low=0.51, mid=0.52, best=0.59), always_keep=1)) == ["best"]


def test_the_number_kept_never_exceeds_the_limit():
    index = ScoredIndex(a=0.60, b=0.59, c=0.58)
    assert list(candidates(index, top_k=2, always_keep=3)) == ["a", "b"]
