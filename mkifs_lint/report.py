"""Text and JSON rendering for mkifs-lint."""

from __future__ import annotations

import json

from .checks import image_layout, stats
from .parser import Buildfile, Diagnostic, Severity

VERSION = "0.1.0"


def render_text(buildfiles: list[Buildfile], show_layout: bool = True, max_layout: int = 40) -> str:
    lines: list[str] = []
    errors = sum(1 for buildfile in buildfiles for item in buildfile.diagnostics if item.severity is Severity.ERROR)
    warnings = sum(1 for buildfile in buildfiles for item in buildfile.diagnostics if item.severity is Severity.WARNING)
    infos = sum(1 for buildfile in buildfiles for item in buildfile.diagnostics if item.severity is Severity.INFO)

    for buildfile in buildfiles:
        counts = stats(buildfile)
        lines.append(f"mkifs-lint {VERSION}  {buildfile.path}")
        def plural(value: int, word: str) -> str:
            return f"{value} {word}" if value == 1 else f"{value} {word}s"

        lines.append(
            f"  entries : {counts['entries']} ({plural(counts['files'], 'file')}, "
            f"{plural(counts['links'], 'link')}, {plural(counts['dirs'], 'dir')}, "
            f"{counts['inline']} inline)"
        )
        file_errors = sum(1 for item in buildfile.diagnostics if item.severity is Severity.ERROR)
        file_warnings = sum(1 for item in buildfile.diagnostics if item.severity is Severity.WARNING)
        file_infos = sum(1 for item in buildfile.diagnostics if item.severity is Severity.INFO)
        lines.append(f"  result  : {file_errors} error(s), {file_warnings} warning(s), {file_infos} note(s)")
        lines.append("")

        for severity, label in ((Severity.ERROR, "ERROR"), (Severity.WARNING, "WARNING"), (Severity.INFO, "NOTE")):
            group = [item for item in buildfile.diagnostics if item.severity is severity]
            if not group:
                continue
            lines.append(f"{label}")
            for item in group:
                lines.append(f"  {item.line:>5}  {item.code}  {item.message}")
                if item.hint:
                    lines.append(f"         hint: {item.hint}")
            lines.append("")

        if show_layout and counts["entries"]:
            layout = image_layout(buildfile)
            lines.append("IMAGE LAYOUT")
            for line, target, kind in layout[:max_layout]:
                lines.append(f"  {target:<44} {kind:<7} line {line}")
            if len(layout) > max_layout:
                lines.append(f"  ... {len(layout) - max_layout} more entries")
            lines.append("")

    verdict = "mkifs would reject this buildfile" if errors else (
        "mkifs would accept this buildfile, with warnings to review" if warnings else "no problem found"
    )
    lines.append(f"SUMMARY: {errors} error(s), {warnings} warning(s), {infos} note(s) - {verdict}")
    return "\n".join(lines)


def render_json(buildfiles: list[Buildfile]) -> str:
    payload = {
        "tool": "mkifs-lint",
        "version": VERSION,
        "buildfiles": [
            {
                "path": buildfile.path,
                "stats": stats(buildfile),
                "ok": not any(item.severity is Severity.ERROR for item in buildfile.diagnostics),
                "diagnostics": [
                    {
                        "code": item.code,
                        "severity": item.severity.value,
                        "line": item.line,
                        "message": item.message,
                        "hint": item.hint,
                    }
                    for item in buildfile.diagnostics
                ],
                "layout": [
                    {"line": line, "target": target, "kind": kind}
                    for line, target, kind in image_layout(buildfile)
                ],
            }
            for buildfile in buildfiles
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def severity_counts(buildfiles: list[Buildfile]) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for buildfile in buildfiles:
        for item in buildfile.diagnostics:
            counts[item.severity.value] += 1
    return counts
