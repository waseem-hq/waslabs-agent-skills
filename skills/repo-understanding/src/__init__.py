"""Waslabs repo-understanding agent skill package."""

from __future__ import annotations

from .analyzer import (
    AnalysisError,
    ArchitectureSignals,
    CIWorkflowSummary,
    ExitCode,
    FolderSummary,
    RepoAnalysis,
    TechnicalTranslation,
    analyze_repository,
    validate_safe_path,
)
from .renderer import (
    export_brief_and_diagram,
    render_infographic_png,
    render_markdown,
)

__version__ = "0.1.0"

__all__ = [
    "AnalysisError",
    "ArchitectureSignals",
    "CIWorkflowSummary",
    "ExitCode",
    "FolderSummary",
    "RepoAnalysis",
    "TechnicalTranslation",
    "__version__",
    "analyze_repository",
    "export_brief_and_diagram",
    "render_infographic_png",
    "render_markdown",
    "validate_safe_path",
]
