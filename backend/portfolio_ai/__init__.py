"""AI pipeline for Portfolio Planner: requirements, evidence and source-grounded plans.

The package does not depend on FastAPI, MySQL or Chroma, so the backend can call it from any
endpoint or worker. See backend/README.md for setup and docs/spec.md for the design.
"""

from .config import Settings
from .domain import (
    EvidenceLabel,
    PlanLimits,
    PortfolioPlan,
    Project,
    Requirement,
    ReviewerComment,
    Revision,
    SourceDocument,
)
from .errors import (
    AccessDeniedError,
    ConfigError,
    InputError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
    PipelineError,
)
from .extraction import confirm_requirements
from .library import ProjectLibrary, load_library, statement_document
from .pipeline import PortfolioPipeline
from .retrieval import RetrievalScope, authorize_scope
from .review import confirm_highlights
from .service import (
    AIService,
    ConflictError,
    NotFoundError,
    error_response,
    evidence_json,
    extraction_json,
    plan_json,
    revision_json,
)

__all__ = [
    "AIService",
    "AccessDeniedError",
    "ConfigError",
    "ConflictError",
    "EvidenceLabel",
    "InputError",
    "InvalidModelOutputError",
    "ModelRefusedError",
    "ModelUnavailableError",
    "NotFoundError",
    "PipelineError",
    "PlanLimits",
    "PortfolioPipeline",
    "PortfolioPlan",
    "Project",
    "ProjectLibrary",
    "Requirement",
    "RetrievalScope",
    "ReviewerComment",
    "Revision",
    "Settings",
    "SourceDocument",
    "authorize_scope",
    "confirm_highlights",
    "confirm_requirements",
    "error_response",
    "evidence_json",
    "extraction_json",
    "load_library",
    "plan_json",
    "revision_json",
    "statement_document",
]
