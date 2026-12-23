"""Dual-audience Markdown briefing and pure-stdlib PNG infographic renderer."""

from __future__ import annotations

import os
import struct
import tempfile
import zlib
from pathlib import Path

from .analyzer import RepoAnalysis

# Minimal 5x7 bitmap font for crisp, dependency-free PNG typography.
FONT_5X7: dict[str, tuple[str, ...]] = {
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10011", "10101", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ",": ("00000", "00000", "00000", "00000", "00100", "00100", "01000"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "&": ("01100", "10010", "10100", "01000", "10101", "10010", "01101"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    ">": ("10000", "01000", "00100", "00010", "00100", "01000", "10000"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
    "#": ("01010", "11111", "01010", "01010", "11111", "01010", "00000"),
}

RGB = tuple[int, int, int]

ARCHETYPE_LABELS: dict[str, tuple[str, str]] = {
    "agent-skills-repo": (
        "reusable AI agent skills repository",
        "AI engineers, platform teams, and autonomous coding agents",
    ),
    "python-service": (
        "Python backend service",
        "application developers, API consumers, and platform operators",
    ),
    "python-package": (
        "Python library / package",
        "Python engineers integrating reusable modules into downstream projects",
    ),
    "node-service": (
        "JavaScript / TypeScript web service",
        "product engineers, frontend/API consumers, and operators",
    ),
    "node-package": (
        "JavaScript / TypeScript package",
        "JavaScript and TypeScript developers",
    ),
    "go-service": (
        "Go service",
        "backend engineers and service operators",
    ),
    "rust-project": (
        "Rust project",
        "systems and application engineers",
    ),
    "general-codebase": (
        "software repository",
        "developers and technical stakeholders reviewing this codebase",
    ),
}


class _Canvas:
    """Lightweight RGB pixel buffer that encodes cleanly to PNG via stdlib zlib."""

    def __init__(self, width: int, height: int, bg: RGB) -> None:
        self.width = width
        self.height = height
        row = bytes(bg) * width
        self._buf = bytearray(row * height)

    def fill_rect(self, x: int, y: int, w: int, h: int, color: RGB) -> None:
        """Fill an axis-aligned rectangle clipped to canvas bounds."""
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width, x + w)
        y1 = min(self.height, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        span = bytes(color) * (x1 - x0)
        stride = self.width * 3
        for row_y in range(y0, y1):
            start = row_y * stride + x0 * 3
            self._buf[start : start + len(span)] = span

    def draw_rect_border(
        self, x: int, y: int, w: int, h: int, color: RGB, thickness: int = 1
    ) -> None:
        """Draw a rectangular outline."""
        self.fill_rect(x, y, w, thickness, color)
        self.fill_rect(x, y + h - thickness, w, thickness, color)
        self.fill_rect(x, y, thickness, h, color)
        self.fill_rect(x + w - thickness, y, thickness, h, color)

    def draw_arrow_right(
        self, x: int, y: int, length: int, color: RGB
    ) -> None:
        """Draw a crisp horizontal arrow pointing right."""
        self.fill_rect(x, y - 2, max(0, length - 8), 4, color)
        head_x = x + length - 8
        for step in range(8):
            half_h = 8 - step
            self.fill_rect(head_x + step, y - half_h, 1, half_h * 2, color)

    def draw_text(
        self, x: int, y: int, text: str, color: RGB, scale: int = 2
    ) -> None:
        """Render uppercase ASCII text using the embedded 5x7 bitmap font."""
        cursor_x = x
        step_x = 6 * scale
        for ch in text.upper():
            glyph = FONT_5X7.get(ch, FONT_5X7[" "])
            for row_idx, bits in enumerate(glyph):
                for col_idx, bit in enumerate(bits):
                    if bit == "1":
                        self.fill_rect(
                            cursor_x + col_idx * scale,
                            y + row_idx * scale,
                            scale,
                            scale,
                            color,
                        )
            cursor_x += step_x

    def to_png_bytes(self) -> bytes:
        """Encode the RGB pixel buffer into a valid PNG byte stream."""
        raw_rows = bytearray()
        stride = self.width * 3
        for row_y in range(self.height):
            raw_rows.append(0)  # Filter type 0 (None)
            start = row_y * stride
            raw_rows.extend(self._buf[start : start + stride])

        compressed = zlib.compress(bytes(raw_rows), level=6)

        def chunk(chunk_type: bytes, payload: bytes) -> bytes:
            crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
            return (
                struct.pack("!I", len(payload))
                + chunk_type
                + payload
                + struct.pack("!I", crc)
            )

        ihdr = struct.pack(
            "!IIBBBBB",
            self.width,
            self.height,
            8,  # bit depth
            2,  # color type: Truecolor RGB
            0,  # compression
            0,  # filter
            0,  # interlace
        )
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", compressed)
            + chunk(b"IEND", b"")
        )


def _atomic_write_bytes(destination: Path, data: bytes) -> int:
    """Atomically write bytes to destination via a same-directory temp file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_target: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=".waslabs-ru-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_target = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_target, destination)
        tmp_target = None
        return len(data)
    finally:
        if tmp_target is not None and tmp_target.exists():
            tmp_target.unlink(missing_ok=True)


def _clip(text: str, max_chars: int) -> str:
    """Shorten text to fit inside fixed-width infographic boxes."""
    clean = " ".join(text.replace("`", "").split())
    if len(clean) <= max_chars:
        return clean
    return f"{clean[: max_chars - 3].rstrip()}..."


def _wrap_lines(items: list[str], max_chars: int, max_lines: int) -> list[str]:
    """Convert bullet strings into wrapped lines bounded by max_lines."""
    lines: list[str] = []
    for item in items:
        words = " ".join(item.replace("`", "").split()).split()
        if not words:
            continue
        current = f"- {words[0]}"
        for word in words[1:]:
            if len(current) + 1 + len(word) <= max_chars:
                current = f"{current} {word}"
            else:
                lines.append(current)
                current = f"  {word}"
                if len(lines) >= max_lines:
                    return lines[:max_lines]
        lines.append(current)
        if len(lines) >= max_lines:
            return lines[:max_lines]
    return lines[:max_lines]


def render_infographic_png(analysis: RepoAnalysis, output_path: Path) -> int:
    """Render a 1200x760 architecture infographic PNG and write it atomically."""
    width, height = 1200, 760
    canvas = _Canvas(width, height, bg=(248, 250, 252))

    # Header banner
    canvas.fill_rect(0, 0, width, 118, (15, 23, 42))
    canvas.fill_rect(0, 118, width, 4, (37, 99, 235))
    title = _clip(f"{analysis.repo_name} - ARCHITECTURE BRIEF", 58)
    canvas.draw_text(36, 28, title, (248, 250, 252), scale=3)

    top_lang = next(iter(analysis.language_counts), "UNKNOWN")
    subtitle = _clip(
        f"TYPE: {analysis.archetype}  |  FILES: {analysis.files_scanned}  |  "
        f"PRIMARY: {top_lang}  |  CI: {len(analysis.ci_workflows)}  |  "
        f"GAPS: {len(analysis.unknowns)}",
        90,
    )
    canvas.draw_text(36, 76, subtitle, (148, 163, 184), scale=2)

    # 4-stage architectural flow cards
    card_w = 258
    card_h = 408
    card_y = 152
    gap = 32
    start_x = 36

    input_items = list(analysis.entrypoints[:4]) or list(
        analysis.signals.inputs_flow[:3]
    )
    module_items = [
        f"{f.name} ({f.file_count} files): {f.bucket}"
        for f in analysis.folder_map[:5]
    ] or ["No top-level subdirectories observed"]

    gov_items: list[str] = []
    if analysis.ci_workflows:
        for wf in analysis.ci_workflows[:2]:
            checks = ", ".join(wf.checks[:3]) or "workflow checks"
            gov_items.append(f"CI {wf.name}: {checks}")
    else:
        gov_items.append("CI workflows: None observed")
    gov_items.extend(analysis.signals.state_governance[:3])

    value_items = list(analysis.signals.value_delivery[:2]) + list(
        analysis.signals.failure_modes[:2]
    )

    cards: list[tuple[str, RGB, list[str]]] = [
        ("1. INPUTS & ENTRY", (37, 99, 235), input_items),
        ("2. CORE MODULES", (79, 70, 229), module_items),
        ("3. GOVERNANCE", (5, 150, 105), gov_items),
        ("4. VALUE & RISKS", (217, 119, 6), value_items),
    ]

    for idx, (heading, accent, items) in enumerate(cards):
        cx = start_x + idx * (card_w + gap)
        canvas.fill_rect(cx, card_y, card_w, card_h, (255, 255, 255))
        canvas.draw_rect_border(cx, card_y, card_w, card_h, (203, 213, 225), 2)
        canvas.fill_rect(cx, card_y, card_w, 10, accent)
        canvas.draw_text(cx + 14, card_y + 24, heading, accent, scale=2)
        canvas.fill_rect(cx + 14, card_y + 46, card_w - 28, 2, (226, 232, 240))

        wrapped = _wrap_lines(items, max_chars=26, max_lines=14)
        line_y = card_y + 62
        for line in wrapped:
            canvas.draw_text(cx + 14, line_y, line, (30, 41, 59), scale=1)
            line_y += 22

        if idx < len(cards) - 1:
            canvas.draw_arrow_right(
                cx + card_w + 5,
                card_y + card_h // 2,
                gap - 10,
                (100, 116, 139),
            )

    # Bottom panel: Explicit Unknowns & Gaps
    panel_y = 588
    panel_h = 132
    panel_w = width - 72
    canvas.fill_rect(36, panel_y, panel_w, panel_h, (255, 255, 255))
    canvas.draw_rect_border(36, panel_y, panel_w, panel_h, (203, 213, 225), 2)
    canvas.fill_rect(36, panel_y, 10, panel_h, (225, 29, 72))
    canvas.draw_text(
        60,
        panel_y + 16,
        "EXPLICIT UNKNOWNS & VERIFICATION GAPS",
        (190, 18, 60),
        scale=2,
    )

    gap_lines = _wrap_lines(list(analysis.unknowns[:4]), max_chars=126, max_lines=4)
    gy = panel_y + 44
    for gline in gap_lines:
        canvas.draw_text(60, gy, gline, (51, 65, 85), scale=1)
        gy += 19

    # Footer
    canvas.draw_text(
        36,
        734,
        "GENERATED STATICALLY BY WASLABS / REPO-UNDERSTANDING (EVIDENCE-GROUNDED)",
        (100, 116, 139),
        scale=1,
    )

    png_bytes = canvas.to_png_bytes()
    return _atomic_write_bytes(output_path, png_bytes)


def _compose_opening(analysis: RepoAnalysis) -> str:
    """Compose a natural, conversational opening grounded strictly in evidence."""
    kind_phrase, audience = ARCHETYPE_LABELS.get(
        analysis.archetype,
        ("software repository", "engineers and technical stakeholders"),
    )
    langs = ", ".join(list(analysis.language_counts.keys())[:3]) or "unspecified files"

    lines: list[str] = []
    if analysis.readme_summary:
        lines.append(
            f"**{analysis.repo_name}** is a {kind_phrase} ({analysis.files_scanned} "
            f"files scanned; primary languages/formats: {langs}). "
            f"According to `{analysis.readme_path}`, {analysis.readme_summary}"
        )
    else:
        lines.append(
            f"**{analysis.repo_name}** appears from its repository layout to be a "
            f"{kind_phrase} ({analysis.files_scanned} files scanned; primary "
            f"languages/formats: {langs}). No descriptive README summary was found, "
            "so everything below is derived strictly from observed manifests, "
            "folders, workflows, and source files."
        )

    why_parts: list[str] = [f"It primarily serves **{audience}**."]
    if analysis.discovered_skills:
        skills_str = ", ".join(f"`{s}`" for s in analysis.discovered_skills)
        why_parts.append(
            f"Right now it packages {len(analysis.discovered_skills)} reusable "
            f"skill(s) ({skills_str}) under a repeatable contract."
        )
    elif analysis.entrypoints:
        why_parts.append(
            f"It exposes {len(analysis.entrypoints)} declared entrypoint(s) "
            "for running or integrating the system."
        )
    if analysis.ci_workflows:
        why_parts.append(
            f"Changes are backed by {len(analysis.ci_workflows)} automated CI "
            "workflow(s) to keep behavior predictable."
        )
    else:
        why_parts.append(
            "Because no CI workflows were observed, teams adopting it should verify "
            "build and test gates before production use."
        )

    lines.append(" ".join(why_parts))
    return "\n\n".join(lines)


def render_markdown(analysis: RepoAnalysis, diagram_rel_path: str) -> str:
    """Render the complete dual-audience Markdown briefing."""
    sections: list[str] = []

    sections.append(f"# Repository Briefing: `{analysis.repo_name}`")
    sections.append(_compose_opening(analysis))

    # Embedded infographic
    sections.append(
        "## Architecture at a Glance\n\n"
        f"![Architecture Infographic for {analysis.repo_name}]({diagram_rel_path})"
    )

    # Folder responsibility map
    folder_lines = [
        "## Main Folders & Real Responsibilities",
        "",
    ]
    if analysis.folder_map:
        folder_lines.extend([
            (
                "| Folder | Architectural Role | Observed Responsibility | "
                "Files | Sample Evidence |"
            ),
            "| --- | --- | --- | ---: | --- |",
        ])
        for folder in analysis.folder_map:
            samples = ", ".join(f"`{p}`" for p in folder.sample_files[:3])
            folder_lines.append(
                f"| `{folder.name}` | {folder.bucket} | {folder.responsibility} | "
                f"{folder.file_count} | {samples} |"
            )
    else:
        folder_lines.append(
            "All observed files live at the repository root; no top-level "
            "subdirectories were found."
        )

    if analysis.absent_buckets:
        absent_str = ", ".join(analysis.absent_buckets)
        folder_lines.append("")
        folder_lines.append(f"**Not observed in this repository:** {absent_str}.")
    sections.append("\n".join(folder_lines))

    # End-to-end purpose & flow
    flow_lines = [
        "## End-to-End Purpose & System Flow",
        "",
        "### 1. How Inputs Enter",
        *[f"- {item}" for item in analysis.signals.inputs_flow],
        "",
        "### 2. How State & Side Effects Are Governed",
        *[f"- {item}" for item in analysis.signals.state_governance],
        "",
        "### 3. Where Failure Modes Live",
        *[f"- {item}" for item in analysis.signals.failure_modes],
        "",
        "### 4. How Value Is Delivered",
        *[f"- {item}" for item in analysis.signals.value_delivery],
    ]
    sections.append("\n".join(flow_lines))

    # Technicalities translated for dual audiences
    trans_lines = [
        "## Technical Concepts in Plain English & Engineering Contracts",
        "",
        (
            "| Concept | Plain-English Analogy | "
            "Concrete Engineering Contract (Observed) |"
        ),
        "| --- | --- | --- |",
    ]
    for item in analysis.translations:
        trans_lines.append(
            f"| **{item.concept}** | {item.plain_english} | "
            f"{item.engineering_contract} |"
        )
    sections.append("\n".join(trans_lines))

    # Evidence inventory
    ev_lines = [
        "## Observed Evidence Inventory",
        "",
        f"- **License:** {analysis.license_name or 'Not detected'}",
        "- **Manifests:** "
        + (
            ", ".join(f"`{m}`" for m in analysis.manifests)
            if analysis.manifests
            else "None detected"
        ),
        "- **Declared Entrypoints:** "
        + (
            "; ".join(analysis.entrypoints)
            if analysis.entrypoints
            else "None declared in manifests"
        ),
        "- **CI Workflows:** "
        + (
            "; ".join(
                f"`{wf.path}` (triggers: {', '.join(wf.triggers)}; checks: "
                f"{', '.join(wf.checks) or 'custom'})"
                for wf in analysis.ci_workflows
            )
            if analysis.ci_workflows
            else "None detected"
        ),
    ]
    if analysis.discovered_skills:
        ev_lines.append(
            "- **Discovered Skills:** "
            + ", ".join(f"`{s}`" for s in analysis.discovered_skills)
        )
    sections.append("\n".join(ev_lines))

    # Explicit unknowns
    unknown_lines = [
        "## Explicit Unknowns & Verification Gaps",
        "",
        *[f"- {gap}" for gap in analysis.unknowns],
    ]
    sections.append("\n".join(unknown_lines))

    return "\n\n".join(sections) + "\n"


def export_brief_and_diagram(
    analysis: RepoAnalysis,
    out_md: Path,
    diagram_png: Path,
) -> tuple[int, int]:
    """Render PNG infographic and Markdown brief atomically, returning byte sizes."""
    diagram_bytes = render_infographic_png(analysis, diagram_png)
    rel_diagram = Path(
        os.path.relpath(diagram_png, start=out_md.parent)
    ).as_posix()
    markdown_text = render_markdown(analysis, rel_diagram)
    md_bytes = _atomic_write_bytes(out_md, markdown_text.encode("utf-8"))
    return md_bytes, diagram_bytes
