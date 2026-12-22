"""Waslabs docx-to-pdf agent skill package."""

from __future__ import annotations

from .converter import (
    ConversionError,
    ConversionReport,
    ExitCode,
    convert_docx_to_pdf,
    find_libreoffice_binary,
)

__version__ = "0.1.0"

__all__ = [
    "ConversionError",
    "ConversionReport",
    "ExitCode",
    "__version__",
    "convert_docx_to_pdf",
    "find_libreoffice_binary",
]
