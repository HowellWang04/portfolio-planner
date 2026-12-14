"""An offline stand-in for the model. There is no AI here.

It matches shared words and copies sentences, so that the interface, the API and CI can run the
whole workflow without credentials. Its output says nothing about how well a real model works
and must never be reported as an evaluation result.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence

from ..domain import ContributionMark, Passage, Project
from ..errors import ModelUnavailableError
from ..prompts import MAX_REQUIREMENT_CHARS, MAX_REQUIREMENTS, PlanInputs, RevisionInputs
from ..textchecks import Voice, clean_claim, content_stems, voice
from ..wire import (
    AssessmentItem,
    CitationItem,
    HighlightItem,
    PlanAnswer,
    ProjectItem,
    ReorderItem,
    RequirementItem,
    RequirementList,
    RevisionAnswer,
    RewriteItem,
)
from .base import GenerationRequest, GenerationResult

_DIMENSIONS = 4096
_BULLET = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")
_PREFERRED = re.compile(r"\b(?:nice to have|preferred|bonus|a plus)\b", re.I)
_CONDITION = re.compile(
    r"\b(?:authoriz|citizen|visa|degree|enrolled|gpa|graduat|relocat|on-?site|hours per week"
    r"|start date|salary)",
    re.I,
)
_ASKS = re.compile(
    r"\b(?:must|should|will|expect|require|need|experience|looking for|familiar)\w*", re.I
)
_SENTENCE = re.compile(r"[^.!?\n][^.!?]*(?:[.!?](?!\s|$)[^.!?]*)*[.!?]?")


class MockEmbedder:
    """Hashed word counts, so the score is plain word overlap."""

    model_id = "offline-word-overlap"
    real_model = False

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [_word_vector(t) for t in texts]

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [_word_vector(t) for t in texts]


class MockGenerator:
    model_id = "offline-copy-sentences"
    real_model = False

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if request.task == "extract_requirements" and isinstance(request.stand_in, str):
            return GenerationResult(text=_requirements(request.stand_in).model_dump_json())
        if request.task == "plan_portfolio" and isinstance(request.stand_in, PlanInputs):
            return GenerationResult(text=_plan(request.stand_in).model_dump_json())
        if request.task == "revise_plan" and isinstance(request.stand_in, RevisionInputs):
            return GenerationResult(text=_revision(request.stand_in).model_dump_json())
        raise ModelUnavailableError("The offline stand-in does not support this step.")


def _word_vector(text: str) -> list[float]:
    counts: Counter[str] = Counter()
    for word in re.findall(r"[A-Za-z][A-Za-z+#]*", text):
        counts.update(content_stems(word))
    vector = [0.0] * _DIMENSIONS
    for word, count in counts.items():
        digest = hashlib.blake2b(word.encode("utf-8"), digest_size=4).digest()
        vector[int.from_bytes(digest, "big") % _DIMENSIONS] += 1.0 + math.log(count)
    return vector


def _requirements(posting: str) -> RequirementList:
    """Bullet lines, plus any sentence with "must". Without bullets, sentences that ask."""
    found: list[tuple[str, bool]] = []
    preferred = False
    has_bullets = any(_BULLET.match(line) for line in posting.splitlines())
    if has_bullets:
        for line in posting.splitlines():
            bullet = _BULLET.match(line)
            if bullet:
                found.append((bullet.group(1), preferred))
            elif line.strip():
                preferred = bool(_PREFERRED.search(line))
    wanted = re.compile(r"\bmust\b", re.I) if has_bullets else _ASKS
    for paragraph in re.split(r"\n\s*\n", posting):
        if not any(_BULLET.match(line) for line in paragraph.splitlines()):
            sentences = re.split(r"(?<=[.!?])\s+", paragraph.strip())
            found += [(s, bool(_PREFERRED.search(s))) for s in sentences if wanted.search(s)]
    items = []
    for quote, is_preferred in found:
        text = clean_claim(quote).rstrip(".")
        condition = bool(_CONDITION.search(text))
        if len(text) <= MAX_REQUIREMENT_CHARS:
            items.append(
                RequirementItem(
                    posting_quote=quote,
                    text=text,
                    priority="preferred" if is_preferred else "required",
                    category="eligibility" if condition else "technology",
                    shown_by_projects=not condition,
                )
            )
    return RequirementList(requirements=items[:MAX_REQUIREMENTS])


def _plan(inputs: PlanInputs) -> PlanAnswer:
    reach = {
        p.project_id: sum(
            any(inputs.passages[sid].project_id == p.project_id for sid in sources)
            for sources in inputs.candidates.values()
        )
        for p in inputs.projects
    }
    ranked = sorted(inputs.projects, key=lambda p: -reach[p.project_id])
    projects: list[ProjectItem] = []
    for project in ranked[: inputs.limits.max_projects]:
        highlights = _highlights(project, inputs)
        if highlights:
            projects.append(
                ProjectItem(project_id=project.project_id, highlights=highlights, angle="")
            )
    used = {r for p in projects for h in p.highlights for r in h.requirement_ids}
    return PlanAnswer(
        requirement_assessments=[
            AssessmentItem(requirement_id=r.requirement_id, supported=r.requirement_id in used)
            for r in inputs.requirements
        ],
        projects=projects,
    )


def _highlights(project: Project, inputs: PlanInputs) -> list[HighlightItem]:
    found: list[HighlightItem] = []
    for passage in inputs.passages.values():
        if passage.project_id != project.project_id:
            continue
        item = _copy_sentence(project, passage, inputs)
        if item is not None:
            found.append(item)
    return found[: inputs.limits.max_highlights_per_project]


def _copy_sentence(project: Project, passage: Passage, inputs: PlanInputs) -> HighlightItem | None:
    wanted = {
        r.requirement_id: content_stems(r.text)
        for r in inputs.requirements
        if passage.source_id in inputs.candidates.get(r.requirement_id, ())
    }
    if not wanted:
        return None  # retrieved only for a requirement that is no longer confirmed
    sentences = [m.group().strip() for m in _SENTENCE.finditer(passage.text)]
    sentences.sort(key=lambda s: -max(len(content_stems(s) & w) for w in wanted.values()))
    for sentence in sentences:
        text = clean_claim(sentence).lstrip("-*• ").rstrip(".")
        if not 25 <= len(text) <= inputs.limits.max_highlight_chars:
            continue
        attribution, contribution = "personal", None
        if project.is_team:
            speaker = voice(sentence)
            if speaker is Voice.TEAM:
                attribution = "team"
            elif speaker is Voice.PERSONAL:
                contribution = _closest_own_part(project, sentence)
            if attribution == "personal" and contribution is None:
                continue
        supports = [r for r, words in wanted.items() if words & content_stems(sentence)]
        return HighlightItem(
            requirement_ids=supports or list(wanted)[:1],
            citations=[CitationItem(source_id=passage.source_id, quote=sentence)],
            attribution="team" if attribution == "team" else "personal",
            contribution_id=contribution,
            text=text,
        )
    return None


def _closest_own_part(project: Project, sentence: str) -> str | None:
    words = content_stems(sentence)
    scored = [
        (len(words & content_stems(c.text)), c.contribution_id)
        for c in project.contributions
        if c.mark is ContributionMark.MINE
    ]
    score, contribution_id = max(scored, default=(0, ""))
    return contribution_id if score else None


def _revision(inputs: RevisionInputs) -> RevisionAnswer:
    """A comment on a highlight shortens it to the first clause of its quote. A comment on the
    whole plan that names a project moves that project first. It reads no meaning into a comment."""
    on_highlight = {c.comment_id: c.highlight_id for c in inputs.comments if c.highlight_id}
    rewrites = []
    for target in inputs.targets:
        comment_id = next((c for c in target.comment_ids if on_highlight.get(c)), None)
        text = _first_clause(target.quotes[0]) if target.quotes else ""
        if comment_id is not None and text and text != target.text:
            rewrites.append(
                RewriteItem(comment_id=comment_id, highlight_id=target.highlight_id, text=text)
            )
    reorder = None
    order = [project_id for project_id, _ in inputs.projects]
    for comment in inputs.comments:
        if comment.highlight_id is not None:
            continue
        said = content_stems(comment.text)
        shared, named = max(
            ((len(content_stems(name) & said), pid) for pid, name in inputs.projects),
            default=(0, ""),
        )
        if shared and named != order[0]:
            after = [named, *(p for p in order if p != named)]
            reorder = ReorderItem(comment_id=comment.comment_id, project_ids=after)
            break
    return RevisionAnswer(rewrites=rewrites, reorder=reorder)


def _first_clause(quote: str) -> str:
    sentence = next((m.group().strip() for m in _SENTENCE.finditer(quote)), quote)
    text = clean_claim(sentence).lstrip("-*• ").rstrip(".")
    clause = re.split(r",\s+|;\s+", text)[0]
    return clause if len(clause) >= 25 else text
