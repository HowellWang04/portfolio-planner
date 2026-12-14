"""The shapes the model must answer in. Everything here is untrusted until validated.

There is no field for an evidence label, a source location or an exclusion reason: code
decides those. Fields are ordered so that the model commits to its evidence (assessments,
then citations) before it writes a claim.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequirementItem(Wire):
    posting_quote: str
    text: str
    priority: Literal["required", "preferred"]
    category: Literal[
        "technology", "practice", "experience", "domain", "education", "eligibility", "other"
    ]
    shown_by_projects: bool


class RequirementList(Wire):
    requirements: list[RequirementItem]


class AssessmentItem(Wire):
    requirement_id: str
    supported: bool


class CitationItem(Wire):
    source_id: str
    quote: str


class HighlightItem(Wire):
    requirement_ids: list[str]
    citations: list[CitationItem]
    attribution: Literal["personal", "team"]
    contribution_id: str | None
    text: str


class ProjectItem(Wire):
    project_id: str
    highlights: list[HighlightItem]
    angle: str


class PlanAnswer(Wire):
    requirement_assessments: list[AssessmentItem]
    projects: list[ProjectItem]


# A revision may reword a highlight or reorder projects, nothing else. There is no field for
# citations, attribution, requirements or confirmation: a rewrite keeps the highlight's own.


class RewriteItem(Wire):
    comment_id: str
    highlight_id: str
    text: str


class ReorderItem(Wire):
    comment_id: str
    project_ids: list[str]


class RevisionAnswer(Wire):
    rewrites: list[RewriteItem]
    reorder: ReorderItem | None
