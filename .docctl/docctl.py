#!/usr/bin/env python3
"""Portable documentation governance for Markdown repositories."""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote


TOOL_VERSION = "0.2.0"
SCHEMA_VERSION = 1
BUNDLE_VERSION = 1
BUNDLE_ROOT = Path(__file__).resolve().parent

FORMAL_TYPES = frozenset({"architecture", "spec", "decision", "guide", "reference"})

TYPE_DIRECTORIES = {
    "architecture": "architecture",
    "spec": "specs",
    "decision": "decisions",
    "guide": "guides",
    "reference": "reference",
    "work": "work",
    "status": "status",
    "debt": "debt",
}

TYPE_FIELDS = {
    "architecture": ("Type", "Status", "Updated", "Owner"),
    "spec": ("Type", "Status", "Updated", "Owner"),
    "decision": (
        "Type",
        "ID",
        "Status",
        "Date",
        "Updated",
        "Owner",
        "Supersedes",
        "Superseded-By",
        "Amends",
        "Amended-By",
    ),
    "guide": ("Type", "Status", "Updated", "Owner"),
    "reference": ("Type", "Status", "Updated", "Owner"),
    "work": (
        "Type",
        "ID",
        "Status",
        "Created",
        "Updated",
        "Owner",
        "Formal-Docs",
        "Retirement",
    ),
    "status": ("Type", "ID", "Status", "Updated", "Owner", "Related"),
    "roadmap": ("Type", "Status", "Updated", "Owner"),
    "debt": (
        "Type",
        "ID",
        "Status",
        "Introduced",
        "Updated",
        "Owner",
        "Related",
    ),
}

TYPE_STATUSES = {
    "architecture": {"current", "deprecated"},
    "spec": {"draft", "accepted", "superseded"},
    "decision": {"proposed", "accepted", "rejected", "superseded"},
    "guide": {"current", "deprecated"},
    "reference": {"current", "deprecated"},
    "work": {"draft", "active", "blocked", "awaiting-validation", "completed"},
    "status": {"planned", "active", "blocked", "usable", "stable"},
    "roadmap": {"active", "paused", "completed"},
    "debt": {"open", "mitigated"},
}

TYPE_SECTIONS = {
    "architecture": ("Purpose", "Boundaries", "Interfaces", "Data Flow", "Invariants", "References"),
    "spec": ("Scope", "Contract", "Semantics", "Compatibility", "Examples"),
    "decision": ("Context", "Decision", "Alternatives", "Consequences"),
    "guide": ("Goal", "Prerequisites", "Procedure", "Verification", "Troubleshooting"),
    "reference": ("Overview", "Syntax", "Semantics", "Compatibility", "Examples"),
    "work": (
        "Goal",
        "Scope",
        "Acceptance Criteria",
        "Implementation Log",
        "Verification",
        "Open Items",
        "Formalization",
        "Retirement",
    ),
    "status": ("Summary", "Current Capabilities", "Blockers", "Validation", "Next Steps"),
    "roadmap": ("Objectives", "Current Priorities", "Later", "Out of Scope"),
    "debt": ("Problem", "Trade-off", "Impact", "Exit Criteria"),
}

ID_PATTERNS = {
    "decision": re.compile(r"ADR-\d{4}$"),
    "work": re.compile(r"WORK-\d{4}-\d{3}$"),
    "status": re.compile(r"STATUS-\d{4}-\d{3}$"),
    "debt": re.compile(r"TD-\d{4}-\d{3}$"),
}

INDEX_TYPES = {
    "decision": ("decisions", "Decision Index"),
    "work": ("work", "Work Index"),
    "debt": ("debt", "Technical Debt Index"),
}

FIELD_RE = re.compile(r"^- ([A-Za-z][A-Za-z0-9-]*):\s*(.*?)\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
REFERENCE_LINK_RE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)")
EXTERNAL_TARGET_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


@dataclass(frozen=True)
class Config:
    root: Path
    docs_root: Path
    mode: str
    profiles: tuple[str, ...]
    enabled_types: frozenset[str]
    tool_version: str
    rumdl_min_version: str
    rumdl_command: str
    format_paths: tuple[str, ...]
    max_document_lines: int
    stale_work_days: int


@dataclass(frozen=True)
class Document:
    path: Path
    relative: str
    title: str
    kind: str
    fields: dict[str, str]
    headings: tuple[str, ...]
    line_count: int


@dataclass(frozen=True)
class Issue:
    path: str
    message: str
    advisory: bool = False

    def render(self, *, force_advisory: bool = False) -> str:
        level = "warning" if self.advisory or force_advisory else "error"
        location = f"{self.path}: " if self.path else ""
        return f"{level}: {location}{self.message}"


@dataclass(frozen=True)
class MarkdownScan:
    headings: tuple[tuple[int, str, int], ...]
    targets: tuple[str, ...]
    problems: tuple[str, ...]


def without_inline_code(line: str) -> str:
    output = list(line)
    index = 0
    while index < len(line):
        if line[index] == "\\" and index + 1 < len(line):
            index += 2
            continue
        if line[index] != "`":
            index += 1
            continue
        run_end = index
        while run_end < len(line) and line[run_end] == "`":
            run_end += 1
        width = run_end - index
        cursor = run_end
        closing: int | None = None
        while cursor < len(line):
            if line[cursor] != "`":
                cursor += 1
                continue
            candidate_end = cursor
            while candidate_end < len(line) and line[candidate_end] == "`":
                candidate_end += 1
            if candidate_end - cursor == width:
                closing = cursor
                break
            cursor = candidate_end
        if closing is None:
            index = run_end
            continue
        for position in range(index, closing + width):
            output[position] = " "
        index = closing + width
    return "".join(output)


def find_closing_bracket(line: str, start: int) -> int | None:
    depth = 1
    index = start + 1
    while index < len(line):
        if line[index] == "\\" and index + 1 < len(line):
            index += 2
            continue
        if line[index] == "[":
            depth += 1
        elif line[index] == "]":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def inline_link_targets(line: str) -> list[str]:
    targets: list[str] = []
    index = 0
    while index < len(line):
        label_start = line.find("[", index)
        if label_start < 0:
            break
        label_end = find_closing_bracket(line, label_start)
        if label_end is None or label_end + 1 >= len(line) or line[label_end + 1] != "(":
            index = label_start + 1
            continue
        cursor = label_end + 2
        while cursor < len(line) and line[cursor] in " \t":
            cursor += 1
        if cursor >= len(line):
            break
        if line[cursor] == "<":
            end = cursor + 1
            while end < len(line) and line[end] != ">":
                end += 2 if line[end] == "\\" and end + 1 < len(line) else 1
            if end < len(line):
                targets.append(line[cursor : end + 1])
                index = end + 1
                continue
            index = cursor + 1
            continue
        destination_start = cursor
        depth = 0
        while cursor < len(line):
            char = line[cursor]
            if char == "\\" and cursor + 1 < len(line):
                cursor += 2
                continue
            if char == "(":
                depth += 1
            elif char == ")":
                if depth == 0:
                    break
                depth -= 1
            elif char.isspace() and depth == 0:
                break
            cursor += 1
        if cursor > destination_start:
            targets.append(line[destination_start:cursor])
        index = max(cursor + 1, label_end + 2)
    return targets


def scan_markdown(text: str) -> MarkdownScan:
    headings: list[tuple[int, str, int]] = []
    targets: list[str] = []
    problems: list[str] = []
    fence_char: str | None = None
    fence_width = 0
    fence_line = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        if fence_char is not None:
            stripped = line.lstrip(" ")
            indent = len(line) - len(stripped)
            run_width = len(stripped) - len(stripped.lstrip(fence_char))
            remainder = stripped[run_width:]
            if indent <= 3 and run_width >= fence_width and not remainder.strip():
                fence_char = None
                fence_width = 0
            continue
        fence_match = FENCE_RE.fullmatch(line)
        if fence_match is not None:
            marker = fence_match.group(2)
            if marker[0] == "`" and "`" in fence_match.group(3):
                problems.append(f"line {line_number}: backtick fence info must not contain backticks")
            else:
                fence_char = marker[0]
                fence_width = len(marker)
                fence_line = line_number
            continue
        if line.startswith("    ") or line.startswith("\t"):
            continue
        visible = without_inline_code(line)
        heading_match = HEADING_RE.fullmatch(visible)
        if heading_match is not None:
            heading = re.sub(r"\s+#+\s*$", "", heading_match.group(2)).strip()
            headings.append((len(heading_match.group(1)), heading, line_number - 1))
        reference_match = REFERENCE_LINK_RE.match(visible)
        if reference_match is not None:
            targets.append(reference_match.group(1))
        targets.extend(inline_link_targets(visible))
    if fence_char is not None:
        problems.append(f"line {fence_line}: unclosed fenced code block")
    return MarkdownScan(tuple(headings), tuple(targets), tuple(problems))


def repository_path(root: Path, value: str, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty repository-relative path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field} must be a repository-relative path without `..`")
    repository_root = root.resolve()
    candidate = (repository_root / path).resolve()
    if not candidate.is_relative_to(repository_root):
        raise ValueError(f"{field} resolves outside the repository: {value}")
    return candidate


def string_list(value: object, field: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{field} must be an array of non-empty strings")
    if not value and not allow_empty:
        raise ValueError(f"{field} must not be empty")
    return tuple(value)


def load_profile_types(bundle_root: Path = BUNDLE_ROOT) -> dict[str, tuple[str, ...]]:
    profile_root = bundle_root / "profiles"
    if not profile_root.is_dir():
        raise ValueError(f"missing bundled profiles: {profile_root}")
    profiles: dict[str, tuple[str, ...]] = {}
    for path in sorted(profile_root.glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        unknown = sorted(set(data) - {"name", "description", "document_types", "directories"})
        if unknown:
            raise ValueError(f"{path}: unknown profile fields: {', '.join(unknown)}")
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError(f"{path}: profile name must be a non-empty string")
        if name in profiles:
            raise ValueError(f"duplicate bundled profile: {name}")
        description = data.get("description")
        if not isinstance(description, str) or not description:
            raise ValueError(f"{path}: description must be a non-empty string")
        kinds = string_list(data.get("document_types"), f"{path}: document_types")
        unknown_kinds = sorted(set(kinds) - TYPE_FIELDS.keys())
        if unknown_kinds:
            raise ValueError(f"{path}: unknown document types: {', '.join(unknown_kinds)}")
        directories = string_list(
            data.get("directories"), f"{path}: directories", allow_empty=True
        )
        if len(directories) != len(set(directories)):
            raise ValueError(f"{path}: directories must not contain duplicates")
        expected_directories = {
            TYPE_DIRECTORIES[kind] for kind in kinds if kind in TYPE_DIRECTORIES
        }
        if set(directories) != expected_directories:
            expected = ", ".join(sorted(expected_directories)) or "none"
            raise ValueError(f"{path}: directories must match document types: {expected}")
        profiles[name] = kinds
    if not profiles:
        raise ValueError(f"no bundled profiles found in {profile_root}")
    return profiles


def load_bundle_manifest(bundle_root: Path = BUNDLE_ROOT) -> tuple[int, str, tuple[str, ...]]:
    path = bundle_root / "manifest.toml"
    if not path.is_file():
        raise ValueError(f"missing bundle manifest: {path}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    unknown = sorted(set(data) - {"bundle_version", "tool_version", "files"})
    if unknown:
        raise ValueError(f"{path}: unknown manifest fields: {', '.join(unknown)}")
    bundle_version = data.get("bundle_version")
    if type(bundle_version) is not int or bundle_version <= 0:
        raise ValueError(f"{path}: bundle_version must be a positive integer")
    tool_version = data.get("tool_version")
    if not isinstance(tool_version, str) or not tool_version:
        raise ValueError(f"{path}: tool_version must be a non-empty string")
    files = string_list(data.get("files"), f"{path}: files")
    if len(files) != len(set(files)):
        raise ValueError(f"{path}: files must not contain duplicates")
    for value in files:
        repository_path(bundle_root, value, f"{path}: files")
    return bundle_version, tool_version, files


def positive_integer(value: object, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def load_config(root: Path) -> Config:
    path = root / "docs-system.toml"
    if not path.is_file():
        raise ValueError(f"missing configuration: {path}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    unknown_top = sorted(
        set(data)
        - {
            "schema_version",
            "tool_version",
            "docs_root",
            "mode",
            "profiles",
            "rumdl_min_version",
            "rumdl_command",
            "format",
            "report",
        }
    )
    if unknown_top:
        raise ValueError(f"unknown configuration fields: {', '.join(unknown_top)}")
    schema_version = data.get("schema_version")
    if type(schema_version) is not int or schema_version != SCHEMA_VERSION:
        raise ValueError(
            f"unsupported schema_version {schema_version!r}; expected {SCHEMA_VERSION}"
        )
    profile_types = load_profile_types()
    profiles = string_list(data.get("profiles"), "profiles")
    if len(profiles) != len(set(profiles)):
        raise ValueError("profiles must not contain duplicates")
    unknown = sorted(set(profiles) - profile_types.keys())
    if unknown:
        raise ValueError(f"unknown profiles: {', '.join(unknown)}")
    enabled_types = frozenset(kind for profile in profiles for kind in profile_types[profile])
    docs_value = data.get("docs_root", "docs")
    docs_root = repository_path(root, docs_value, "docs_root")
    mode = data.get("mode", "enforced")
    if not isinstance(mode, str):
        raise ValueError("mode must be a string")
    if mode not in {"advisory", "enforced"}:
        raise ValueError("mode must be advisory or enforced")
    format_data = data.get("format", {})
    report_data = data.get("report", {})
    if not isinstance(format_data, dict):
        raise ValueError("format must be a table")
    if not isinstance(report_data, dict):
        raise ValueError("report must be a table")
    unknown_format = sorted(set(format_data) - {"paths"})
    unknown_report = sorted(set(report_data) - {"max_document_lines", "stale_work_days"})
    if unknown_format:
        raise ValueError(f"unknown format fields: {', '.join(unknown_format)}")
    if unknown_report:
        raise ValueError(f"unknown report fields: {', '.join(unknown_report)}")
    format_paths = string_list(format_data.get("paths", ["README.md", "docs"]), "format.paths")
    for value in format_paths:
        repository_path(root, value, "format.paths")
    tool_version = data.get("tool_version", "")
    rumdl_min_version = data.get("rumdl_min_version", "0.2.37")
    rumdl_command = data.get("rumdl_command", "rumdl")
    for field, value in (
        ("tool_version", tool_version),
        ("rumdl_min_version", rumdl_min_version),
        ("rumdl_command", rumdl_command),
    ):
        if not isinstance(value, str) or not value:
            raise ValueError(f"{field} must be a non-empty string")
    return Config(
        root=root.resolve(),
        docs_root=docs_root,
        mode=mode,
        profiles=profiles,
        enabled_types=enabled_types,
        tool_version=tool_version,
        rumdl_min_version=rumdl_min_version,
        rumdl_command=rumdl_command,
        format_paths=format_paths,
        max_document_lines=positive_integer(
            report_data.get("max_document_lines", 500), "report.max_document_lines"
        ),
        stale_work_days=positive_integer(
            report_data.get("stale_work_days", 90), "report.stale_work_days"
        ),
    )


def strip_ticks(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
        return value[1:-1]
    return value


def parse_list(value: str) -> tuple[str, ...]:
    normalized = value.replace("`", "").strip()
    if normalized.casefold() in {"none", "not-required"}:
        return ()
    return tuple(item.strip() for item in normalized.split(",") if item.strip())


def valid_date(value: str) -> bool:
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def parse_document(path: Path, config: Config, expected_kind: str) -> tuple[Document | None, list[Issue]]:
    relative = path.relative_to(config.root).as_posix()
    issues: list[Issue] = []
    try:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
    except UnicodeDecodeError:
        return None, [Issue(relative, "file must be UTF-8")]
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        return None, [Issue(relative, "first line must be a non-empty H1 title")]
    scan = scan_markdown(text)
    issues.extend(Issue(relative, problem) for problem in scan.problems)
    h1_lines = [line_number for level, _, line_number in scan.headings if level == 1]
    if h1_lines != [0]:
        issues.append(Issue(relative, "document must contain exactly one H1 on the first line"))

    index = 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    fields: dict[str, str] = {}
    while index < len(lines):
        match = FIELD_RE.fullmatch(lines[index])
        if match is None:
            break
        key, raw_value = match.groups()
        if key in fields:
            issues.append(Issue(relative, f"duplicate metadata field {key}"))
        value = strip_ticks(raw_value)
        if not value:
            issues.append(Issue(relative, f"metadata field {key} must not be empty"))
        fields[key] = value
        index += 1

    expected_fields = TYPE_FIELDS[expected_kind]
    missing = [field for field in expected_fields if field not in fields]
    unknown = sorted(set(fields) - set(expected_fields))
    if missing:
        issues.append(Issue(relative, f"missing metadata fields: {', '.join(missing)}"))
    if unknown:
        issues.append(Issue(relative, f"unknown metadata fields: {', '.join(unknown)}"))
    if fields.get("Type") != expected_kind:
        issues.append(Issue(relative, f"Type must be `{expected_kind}`"))
    status = fields.get("Status")
    if status and status not in TYPE_STATUSES[expected_kind]:
        allowed = ", ".join(sorted(TYPE_STATUSES[expected_kind]))
        issues.append(Issue(relative, f"Status must be one of: {allowed}"))

    for field in ("Date", "Created", "Updated", "Introduced"):
        value = fields.get(field)
        if value and not valid_date(value):
            issues.append(Issue(relative, f"{field} must be a real ISO date"))

    identifier = fields.get("ID")
    pattern = ID_PATTERNS.get(expected_kind)
    if identifier and pattern and pattern.fullmatch(identifier) is None:
        issues.append(Issue(relative, f"invalid {expected_kind} ID: {identifier}"))
    if expected_kind == "decision" and identifier:
        expected_prefix = f"{identifier}-".casefold()
        if not path.name.casefold().startswith(expected_prefix):
            issues.append(Issue(relative, f"decision filename must start with {identifier}-"))
    if expected_kind == "debt" and identifier:
        expected_prefix = f"{identifier}-".casefold()
        if not path.name.casefold().startswith(expected_prefix):
            issues.append(Issue(relative, f"debt filename must start with {identifier}-"))

    headings = tuple(heading for level, heading, _ in scan.headings if level == 2)
    required_sections = TYPE_SECTIONS[expected_kind]
    positions: list[int] = []
    for section in required_sections:
        count = headings.count(section)
        if count == 0:
            issues.append(Issue(relative, f"missing required section: {section}"))
        elif count > 1:
            issues.append(Issue(relative, f"duplicate required section: {section}"))
        else:
            positions.append(headings.index(section))
    if len(positions) == len(required_sections) and positions != sorted(positions):
        issues.append(Issue(relative, "required sections are out of order"))

    heading_lines = [
        (line_index, heading)
        for level, heading, line_index in scan.headings
        if level == 2
    ]
    for position, (line_index, heading) in enumerate(heading_lines):
        if heading not in required_sections:
            continue
        end = heading_lines[position + 1][0] if position + 1 < len(heading_lines) else len(lines)
        if not any(line.strip() for line in lines[line_index + 1 : end]):
            issues.append(Issue(relative, f"section must not be empty: {heading}"))

    return (
        Document(
            path=path,
            relative=relative,
            title=lines[0][2:].strip(),
            kind=expected_kind,
            fields=fields,
            headings=headings,
            line_count=len(lines),
        ),
        issues,
    )


def managed_paths(config: Config) -> tuple[list[tuple[Path, str]], list[Issue]]:
    paths: list[tuple[Path, str]] = []
    issues: list[Issue] = []
    if not config.docs_root.is_dir():
        return [], [Issue(config.docs_root.relative_to(config.root).as_posix(), "missing docs root")]
    for kind, directory in TYPE_DIRECTORIES.items():
        if kind not in config.enabled_types:
            continue
        base = config.docs_root / directory
        if not base.is_dir():
            issues.append(Issue(base.relative_to(config.root).as_posix(), "missing profile directory"))
            continue
        for path in sorted(base.rglob("*.md")):
            if path.name in {"README.md", "INDEX.md"}:
                continue
            paths.append((path, kind))
    if "roadmap" in config.enabled_types:
        roadmap = config.docs_root / "roadmap.md"
        if roadmap.is_file():
            paths.append((roadmap, "roadmap"))
        else:
            issues.append(Issue(roadmap.relative_to(config.root).as_posix(), "missing execution roadmap"))
    return paths, issues


def load_documents(config: Config) -> tuple[list[Document], list[Issue]]:
    managed, issues = managed_paths(config)
    documents: list[Document] = []
    for path, kind in managed:
        document, document_issues = parse_document(path, config, kind)
        issues.extend(document_issues)
        if document is not None:
            documents.append(document)
    return documents, issues


def validate_ids(documents: list[Document]) -> list[Issue]:
    issues: list[Issue] = []
    seen: dict[str, str] = {}
    for document in documents:
        identifier = document.fields.get("ID")
        if not identifier:
            continue
        normalized = identifier.casefold()
        if normalized in seen:
            issues.append(Issue(document.relative, f"ID {identifier} already used by {seen[normalized]}"))
        else:
            seen[normalized] = document.relative
    return issues


def find_cycle(graph: dict[str, set[str]]) -> list[str] | None:
    visited: set[str] = set()
    active: list[str] = []
    active_set: set[str] = set()

    def visit(node: str) -> list[str] | None:
        if node in active_set:
            start = active.index(node)
            return active[start:] + [node]
        if node in visited:
            return None
        active.append(node)
        active_set.add(node)
        for target in sorted(graph.get(node, ())):
            cycle = visit(target)
            if cycle:
                return cycle
        active.pop()
        active_set.remove(node)
        visited.add(node)
        return None

    for node in sorted(graph):
        cycle = visit(node)
        if cycle:
            return cycle
    return None


def validate_decisions(documents: list[Document]) -> list[Issue]:
    issues: list[Issue] = []
    decisions = {document.fields.get("ID"): document for document in documents if document.kind == "decision"}
    decisions.pop(None, None)
    relations = {
        "Supersedes": "Superseded-By",
        "Superseded-By": "Supersedes",
        "Amends": "Amended-By",
        "Amended-By": "Amends",
    }
    graph: dict[str, set[str]] = {identifier: set() for identifier in decisions}
    for identifier, document in decisions.items():
        for field, inverse in relations.items():
            targets = parse_list(document.fields.get(field, "none"))
            if len(targets) != len(set(targets)):
                issues.append(Issue(document.relative, f"{field} contains duplicate IDs"))
            for target in targets:
                if target == identifier:
                    issues.append(Issue(document.relative, f"{field} must not reference itself"))
                    continue
                target_document = decisions.get(target)
                if target_document is None:
                    issues.append(Issue(document.relative, f"{field} references missing decision {target}"))
                    continue
                if identifier not in parse_list(target_document.fields.get(inverse, "none")):
                    issues.append(Issue(document.relative, f"{target} must list {identifier} in {inverse}"))
                if field in {"Supersedes", "Amends"}:
                    graph[identifier].add(target)
        if parse_list(document.fields.get("Supersedes", "none")) and document.fields.get("Status") != "accepted":
            issues.append(Issue(document.relative, "only an accepted decision may supersede another decision"))
        if parse_list(document.fields.get("Amends", "none")) and document.fields.get("Status") != "accepted":
            issues.append(Issue(document.relative, "only an accepted decision may amend another decision"))
        superseded_by = parse_list(document.fields.get("Superseded-By", "none"))
        if bool(superseded_by) != (document.fields.get("Status") == "superseded"):
            issues.append(Issue(document.relative, "superseded status must match Superseded-By"))
    cycle = find_cycle(graph)
    if cycle:
        issues.append(Issue("docs/decisions", f"decision relationship cycle: {' -> '.join(cycle)}"))
    return issues


def validate_work(documents: list[Document], config: Config) -> list[Issue]:
    issues: list[Issue] = []
    document_by_path = {document.path.resolve(): document for document in documents}
    for document in documents:
        if document.kind != "work":
            continue
        if document.fields.get("Retirement") != "user-decision":
            issues.append(Issue(document.relative, "Retirement must be `user-decision`"))
        formal_docs = document.fields.get("Formal-Docs", "none")
        targets = parse_list(formal_docs)
        if document.fields.get("Status") == "completed" and not targets and formal_docs != "not-required":
            issues.append(
                Issue(
                    document.relative,
                    "completed work must list Formal-Docs or explicitly use `not-required`",
                )
            )
        for target in targets:
            try:
                candidate = repository_path(config.root, target, "Formal-Docs")
            except ValueError:
                issues.append(Issue(document.relative, f"Formal-Docs target escapes repository: {target}"))
                continue
            target_document = document_by_path.get(candidate)
            if target_document is None or target_document.kind not in FORMAL_TYPES:
                issues.append(Issue(document.relative, f"Formal-Docs target is not a formal document: {target}"))
    return issues


def heading_anchors(path: Path) -> set[str]:
    counts: dict[str, int] = {}
    anchors: set[str] = set()
    scan = scan_markdown(path.read_text(encoding="utf-8"))
    for _, raw_heading, _ in scan.headings:
        heading = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", raw_heading)
        heading = heading.replace("`", "").strip().casefold()
        chars: list[str] = []
        for char in heading:
            category = unicodedata.category(char)
            if char.isspace():
                chars.append("-")
            elif char in {"-", "_"} or category[0] in {"L", "N"}:
                chars.append(char)
        base = "".join(chars)
        count = counts.get(base, 0)
        counts[base] = count + 1
        anchors.add(base if count == 0 else f"{base}-{count}")
    return anchors


def markdown_files(config: Config) -> list[Path]:
    paths = list(config.root.glob("*.md"))
    if config.docs_root.is_dir():
        paths.extend(config.docs_root.rglob("*.md"))
    return sorted(set(paths))


def extract_targets(text: str) -> list[str]:
    return list(scan_markdown(text).targets)


def validate_links(config: Config) -> list[Issue]:
    issues: list[Issue] = []
    work_root = (config.docs_root / "work").resolve()
    formal_roots = {
        (config.docs_root / directory).resolve()
        for kind, directory in TYPE_DIRECTORIES.items()
        if kind in {"architecture", "spec", "decision", "guide", "reference"}
    }
    repository_root = config.root.resolve()
    for source in markdown_files(config):
        relative = source.relative_to(config.root).as_posix()
        for raw_target in extract_targets(source.read_text(encoding="utf-8")):
            target = raw_target.strip()
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if EXTERNAL_TARGET_RE.match(target):
                continue
            path_part, separator, fragment = unquote(target).partition("#")
            path_part = path_part.split("?", 1)[0]
            if path_part.startswith("/"):
                candidate = (repository_root / path_part.lstrip("/")).resolve()
            elif path_part:
                candidate = (source.parent / path_part).resolve()
            else:
                candidate = source.resolve()
            if not candidate.is_relative_to(repository_root):
                issues.append(Issue(relative, f"local link escapes repository: {raw_target}"))
                continue
            if not candidate.exists():
                issues.append(Issue(relative, f"local link target does not exist: {raw_target}"))
                continue
            source_resolved = source.resolve()
            if any(source_resolved.is_relative_to(root) for root in formal_roots):
                if candidate.is_relative_to(work_root):
                    issues.append(Issue(relative, f"formal document must not depend on work: {raw_target}"))
            if separator and fragment and candidate.is_file() and candidate.suffix.casefold() == ".md":
                if fragment.casefold() not in heading_anchors(candidate):
                    issues.append(Issue(relative, f"heading fragment does not exist: {raw_target}"))
    return issues


def index_text(kind: str, documents: list[Document], index_path: Path) -> str:
    _, title = INDEX_TYPES[kind]
    selected = sorted(
        (document for document in documents if document.kind == kind),
        key=lambda document: (document.fields.get("ID", ""), document.relative),
    )
    lines = [
        f"# {title}",
        "",
        "This file is generated by `python3 .docctl/docctl.py index`. Do not edit it manually.",
        "",
    ]
    if not selected:
        lines.extend(["No records.", ""])
        return "\n".join(lines)
    if kind == "decision":
        lines.extend(["| ID | Status | Date | Decision |", "| --- | --- | --- | --- |"])
        date_field = "Date"
    elif kind == "work":
        lines.extend(["| ID | Status | Updated | Work |", "| --- | --- | --- | --- |"])
        date_field = "Updated"
    else:
        lines.extend(["| ID | Status | Introduced | Debt |", "| --- | --- | --- | --- |"])
        date_field = "Introduced"
    for document in selected:
        link = document.path.relative_to(index_path.parent).as_posix()
        link = quote(link, safe="/-._~")
        title = document.title.replace("\\", "\\\\").replace("|", "\\|")
        title = title.replace("[", "\\[").replace("]", "\\]")
        link_label = f"[{title}]({link})"
        lines.append(
            f"| {document.fields.get('ID', '')} | {document.fields.get('Status', '')} | "
            f"{document.fields.get(date_field, '')} | {link_label} |"
        )
    lines.append("")
    return "\n".join(lines)


def expected_indexes(config: Config, documents: list[Document]) -> dict[Path, str]:
    indexes: dict[Path, str] = {}
    for kind, (directory, _) in INDEX_TYPES.items():
        if kind not in config.enabled_types:
            continue
        path = config.docs_root / directory / "INDEX.md"
        indexes[path] = index_text(kind, documents, path)
    return indexes


def validate_indexes(config: Config, documents: list[Document]) -> list[Issue]:
    issues: list[Issue] = []
    for path, expected in expected_indexes(config, documents).items():
        relative = path.relative_to(config.root).as_posix()
        if not path.is_file():
            issues.append(Issue(relative, "missing generated index; run docctl.py index"))
        elif path.read_text(encoding="utf-8") != expected:
            issues.append(Issue(relative, "generated index is stale; run docctl.py index"))
    return issues


def semantic_check(config: Config) -> tuple[list[Document], list[Issue]]:
    documents, issues = load_documents(config)
    issues.extend(validate_ids(documents))
    issues.extend(validate_decisions(documents))
    issues.extend(validate_work(documents, config))
    issues.extend(validate_links(config))
    issues.extend(validate_indexes(config, documents))
    return documents, issues


def print_issues(issues: list[Issue], *, advisory: bool = False) -> None:
    for issue in issues:
        print(issue.render(force_advisory=advisory), file=sys.stderr)


def command_check(config: Config) -> int:
    documents, issues = semantic_check(config)
    advisory = config.mode == "advisory"
    print_issues(issues, advisory=advisory)
    if issues and not advisory:
        return 1
    print(f"documentation checks passed ({len(documents)} managed documents)")
    return 0


def command_index(config: Config) -> int:
    documents, issues = load_documents(config)
    if issues:
        print_issues(issues, advisory=config.mode == "advisory")
        if config.mode == "enforced":
            return 1
    for path, content in expected_indexes(config, documents).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"generated {path.relative_to(config.root)}")
    return 0


def version_tuple(value: str) -> tuple[int, ...]:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", value)
    return tuple(int(part) for part in match.groups()) if match else ()


def rumdl_status(config: Config) -> tuple[str | None, str | None]:
    command = config.rumdl_command
    command_path = Path(command)
    if command_path.is_absolute():
        executable = str(command_path) if command_path.is_file() else None
    elif len(command_path.parts) > 1:
        try:
            candidate = repository_path(config.root, command, "rumdl_command")
        except ValueError as error:
            return None, str(error)
        executable = str(candidate) if candidate.is_file() else None
    else:
        executable = shutil.which(command)
    if executable is None:
        return None, (
            f"rumdl executable {command!r} was not found; install a prebuilt binary "
            "or install rumdl with Cargo"
        )
    result = subprocess.run([executable, "--version"], capture_output=True, text=True, check=False)
    output = (result.stdout or result.stderr).strip()
    if result.returncode != 0:
        return None, f"unable to query rumdl version: {output}"
    current = version_tuple(output)
    minimum = version_tuple(config.rumdl_min_version)
    if not current or current < minimum:
        return executable, f"rumdl {config.rumdl_min_version}+ required; found {output}"
    return executable, None


def existing_format_paths(config: Config) -> list[str]:
    return [value for value in config.format_paths if (config.root / value).exists()]


def run_rumdl(config: Config, command: str, *options: str) -> int:
    executable, problem = rumdl_status(config)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    config_path = config.root / ".rumdl.toml"
    args = [executable, "-c", str(config_path), command, *options, *existing_format_paths(config)]
    return subprocess.run(args, cwd=config.root, check=False).returncode


def command_verify(config: Config) -> int:
    doctor_result = command_doctor(config)
    semantic_result = command_check(config)
    format_result = run_rumdl(config, "fmt", "--check")
    lint_result = run_rumdl(config, "check")
    if doctor_result or semantic_result or format_result or lint_result:
        return 1
    print("documentation verification passed")
    return 0


def command_doctor(config: Config) -> int:
    problems: list[str] = []
    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        problems.append("Python 3.11+ is required")
    if config.tool_version != TOOL_VERSION:
        problems.append(
            f"docs-system.toml expects docctl {config.tool_version or '<missing>'}; "
            f"running {TOOL_VERSION}"
        )
    try:
        bundle_version, bundle_tool_version, bundle_files = load_bundle_manifest()
        if bundle_version != BUNDLE_VERSION:
            problems.append(
                f"bundle manifest version is {bundle_version}; running bundle expects {BUNDLE_VERSION}"
            )
        if bundle_tool_version != TOOL_VERSION:
            problems.append(
                f"bundle manifest expects docctl {bundle_tool_version}; running {TOOL_VERSION}"
            )
        for value in bundle_files:
            if not (BUNDLE_ROOT / value).is_file():
                problems.append(f"bundle asset is missing: {value}")
    except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
        problems.append(str(error))
    executable, rumdl_problem = rumdl_status(config)
    if rumdl_problem:
        problems.append(rumdl_problem)
    else:
        result = subprocess.run([executable, "--version"], capture_output=True, text=True, check=False)
        print(f"rumdl: {result.stdout.strip()}")
    if not (config.root / ".rumdl.toml").is_file():
        problems.append("missing .rumdl.toml")
    gitignore = config.root / ".gitignore"
    if not gitignore.is_file() or ".rumdl_cache/" not in gitignore.read_text(encoding="utf-8"):
        problems.append(".gitignore should contain .rumdl_cache/")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(
        f"docctl: {TOOL_VERSION}; schema: {SCHEMA_VERSION}; "
        f"bundle: {BUNDLE_VERSION}; environment ready"
    )
    return 0


def command_report(config: Config) -> int:
    documents, issues = load_documents(config)
    print(f"managed documents: {len(documents)}")
    by_kind: dict[str, int] = {}
    for document in documents:
        by_kind[document.kind] = by_kind.get(document.kind, 0) + 1
    for kind, count in sorted(by_kind.items()):
        print(f"  {kind}: {count}")
    flagged = [document for document in documents if document.line_count > config.max_document_lines]
    print(f"size review suggested: {len(flagged)}")
    for document in sorted(flagged, key=lambda item: item.line_count, reverse=True):
        print(f"  {document.line_count:5d} {document.relative}")
    today = dt.date.today()
    for document in documents:
        if document.kind != "work" or document.fields.get("Status") == "completed":
            continue
        updated = document.fields.get("Updated")
        if updated and valid_date(updated):
            age = (today - dt.date.fromisoformat(updated)).days
            if age > config.stale_work_days:
                print(f"  stale work ({age} days): {document.relative}")
    if issues:
        print_issues(issues, advisory=True)
    return 0


def slugify(value: str) -> str:
    result: list[str] = []
    pending_separator = False
    for char in unicodedata.normalize("NFKC", value).casefold():
        if unicodedata.category(char)[0] in {"L", "N"}:
            if pending_separator and result:
                result.append("-")
            result.append(char)
            pending_separator = False
        else:
            pending_separator = True
    return "".join(result).strip("-")


def next_identifier(kind: str, documents: list[Document]) -> str:
    year = dt.date.today().year
    identifiers = [document.fields.get("ID", "") for document in documents if document.kind == kind]
    if kind == "decision":
        numbers = [int(value.split("-")[1]) for value in identifiers if ID_PATTERNS[kind].fullmatch(value)]
        return f"ADR-{max(numbers, default=0) + 1:04d}"
    prefixes = {"work": "WORK", "status": "STATUS", "debt": "TD"}
    prefix = prefixes[kind]
    pattern = re.compile(rf"{prefix}-{year}-(\d{{3}})$")
    numbers = [int(match.group(1)) for value in identifiers if (match := pattern.fullmatch(value))]
    return f"{prefix}-{year}-{max(numbers, default=0) + 1:03d}"


def template_text(kind: str) -> str:
    path = BUNDLE_ROOT / "templates" / f"{kind}.md"
    if not path.is_file():
        raise ValueError(f"missing template: {path}")
    return path.read_text(encoding="utf-8")


def command_new(config: Config, kind: str, title: str, owner: str) -> int:
    if kind not in config.enabled_types or kind == "roadmap":
        print(f"error: document type {kind} is not enabled or cannot be created with new", file=sys.stderr)
        return 1
    documents, issues = load_documents(config)
    if issues and config.mode == "enforced":
        print_issues(issues)
        return 1
    identifier = ""
    if kind in {"decision", "work", "debt"}:
        identifier = next_identifier(kind, documents)
    elif kind == "status":
        identifier = next_identifier(kind, documents)
    slug = slugify(title) or identifier.casefold()
    directory = config.docs_root / TYPE_DIRECTORIES[kind]
    filename = f"{identifier}-{slug}.md" if kind in {"decision", "debt"} else f"{slug}.md"
    path = directory / filename
    if path.exists():
        print(f"error: file already exists: {path}", file=sys.stderr)
        return 1
    replacements = {
        "@TITLE@": title,
        "@DATE@": dt.date.today().isoformat(),
        "@OWNER@": owner,
        "@ID@": identifier,
    }
    content = template_text(kind)
    for marker, value in replacements.items():
        content = content.replace(marker, value)
    directory.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"created {path.relative_to(config.root)}")
    return command_index(config)


RUMDL_TEMPLATE = """[global]
disable = ["MD013"]
exclude = [".rumdl_cache/**", "**/.rumdl_cache/**"]
flavor = "standard"
respect-gitignore = true

[MD003]
style = "atx"

[MD004]
style = "dash"

[MD048]
style = "backtick"

[MD051]
anchor-style = "github"
ignore-case = true
"""


def config_template(profiles: tuple[str, ...]) -> str:
    profile_values = ", ".join(f'"{profile}"' for profile in profiles)
    return f'''schema_version = {SCHEMA_VERSION}
tool_version = "{TOOL_VERSION}"
docs_root = "docs"
mode = "enforced"
profiles = [{profile_values}]
rumdl_min_version = "0.2.37"
rumdl_command = "rumdl"

[format]
paths = ["README.md", "AGENTS.md", "docs"]

[report]
max_document_lines = 500
stale_work_days = 90
'''


def profile_readme(name: str) -> str:
    title = name.replace("-", " ").title()
    return f"# {title}\n\nThis directory is managed by General Docs.\n"


def ensure_directory(path: Path, created_directories: list[Path]) -> None:
    missing: list[Path] = []
    current = path
    while not current.exists():
        missing.append(current)
        current = current.parent
    if not current.is_dir():
        raise ValueError(f"directory parent is not a directory: {current}")
    for directory in reversed(missing):
        directory.mkdir()
        created_directories.append(directory)


def write_new(path: Path, content: str, created_files: list[Path], created_directories: list[Path]) -> None:
    ensure_directory(path.parent, created_directories)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(content)
    created_files.append(path)


def rollback_init(
    created_files: list[Path], created_directories: list[Path], bundle_target: Path
) -> None:
    for path in reversed(created_files):
        path.unlink(missing_ok=True)
    if bundle_target.is_dir():
        shutil.rmtree(bundle_target)
    for path in reversed(created_directories):
        try:
            path.rmdir()
        except OSError:
            pass


def command_init(target: Path, profiles: tuple[str, ...]) -> int:
    target = target.resolve()
    profile_types = load_profile_types()
    if not profiles:
        print("error: at least one profile is required", file=sys.stderr)
        return 1
    if len(profiles) != len(set(profiles)):
        print("error: profiles must not contain duplicates", file=sys.stderr)
        return 1
    unknown = sorted(set(profiles) - profile_types.keys())
    if unknown:
        print(f"error: unknown profiles: {', '.join(unknown)}", file=sys.stderr)
        return 1
    if target.exists() and not target.is_dir():
        print(f"error: init target is not a directory: {target}", file=sys.stderr)
        return 1
    if (target / "docs-system.toml").exists():
        print("error: docs-system.toml already exists; init never overwrites it", file=sys.stderr)
        return 1
    bundle_target = target / ".docctl"
    if bundle_target.exists():
        print(f"error: bundle target already exists: {bundle_target}", file=sys.stderr)
        return 1
    _, _, bundle_files = load_bundle_manifest()
    missing_assets = [value for value in bundle_files if not (BUNDLE_ROOT / value).is_file()]
    if missing_assets:
        print(f"error: source bundle is incomplete: {', '.join(missing_assets)}", file=sys.stderr)
        return 1
    enabled_types = {kind for profile in profiles for kind in profile_types[profile]}
    index_paths = [
        target / "docs" / directory / "INDEX.md"
        for kind, (directory, _) in INDEX_TYPES.items()
        if kind in enabled_types
    ]
    conflict = next((path for path in index_paths if path.exists()), None)
    if conflict is not None:
        print(f"error: init never overwrites an existing generated index: {conflict}", file=sys.stderr)
        return 1

    created_files: list[Path] = []
    created_directories: list[Path] = []
    try:
        ensure_directory(target, created_directories)
        with tempfile.TemporaryDirectory(prefix=".docctl-stage-", dir=target.parent) as temporary:
            staged_bundle = Path(temporary) / ".docctl"
            shutil.copytree(
                BUNDLE_ROOT,
                staged_bundle,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            )
            staged_bundle.replace(bundle_target)
        rumdl_path = target / ".rumdl.toml"
        if not rumdl_path.exists():
            write_new(rumdl_path, RUMDL_TEMPLATE, created_files, created_directories)
        else:
            print("warning: existing .rumdl.toml retained; merge General Docs rules manually")
        gitignore = target / ".gitignore"
        if not gitignore.exists():
            write_new(
                gitignore,
                ".rumdl_cache/\n__pycache__/\n*.py[cod]\n",
                created_files,
                created_directories,
            )
        elif ".rumdl_cache/" not in gitignore.read_text(encoding="utf-8"):
            print("warning: add .rumdl_cache/ to the existing .gitignore")

        docs_root = target / "docs"
        ensure_directory(docs_root, created_directories)
        docs_readme = docs_root / "README.md"
        if not docs_readme.exists():
            write_new(
                docs_readme,
                "# Documentation\n\nCode and tests are runtime truth. Active work documents govern "
                "implementation intent; formal documents describe stable facts.\n",
                created_files,
                created_directories,
            )
        for kind, directory in TYPE_DIRECTORIES.items():
            if kind not in enabled_types:
                continue
            path = docs_root / directory
            ensure_directory(path, created_directories)
            readme = path / "README.md"
            if not readme.exists():
                write_new(readme, profile_readme(directory), created_files, created_directories)
        if "roadmap" in enabled_types:
            roadmap = docs_root / "roadmap.md"
            if not roadmap.exists():
                template = template_text("roadmap")
                template = template.replace("@DATE@", dt.date.today().isoformat()).replace(
                    "@OWNER@", "project"
                )
                write_new(roadmap, template, created_files, created_directories)
        config_path = target / "docs-system.toml"
        write_new(config_path, config_template(profiles), created_files, created_directories)
        initialized = load_config(target)
        documents, issues = load_documents(initialized)
        if issues:
            raise ValueError("initial document validation failed: " + "; ".join(issue.message for issue in issues))
        for path, content in expected_indexes(initialized, documents).items():
            write_new(path, content, created_files, created_directories)
            print(f"generated {path.relative_to(target)}")
    except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
        rollback_init(created_files, created_directories, bundle_target)
        print(f"error: initialization rolled back: {error}", file=sys.stderr)
        return 1
    print(f"initialized General Docs in {target}")
    return 0


def command_audit(root: Path) -> int:
    config_path = root / "docs-system.toml"
    if config_path.is_file():
        config = load_config(root)
        documents, issues = semantic_check(config)
        print(f"audit: {len(documents)} managed documents, {len(issues)} findings")
        print_issues(issues, advisory=True)
        return 0
    docs_root = root / "docs"
    markdown = sorted(docs_root.rglob("*.md")) if docs_root.is_dir() else []
    print(f"audit: no docs-system.toml; found {len(markdown)} Markdown files under docs/")
    mappings = {
        "docs/project/modules": "docs/architecture",
        "docs/project/design": "docs/specs",
        "docs/project/adr": "docs/decisions",
        "docs/project/status": "docs/status",
        "docs/project/debt": "docs/debt",
        "docs/work": "docs/work",
    }
    for old, new in mappings.items():
        if (root / old).exists():
            print(f"  suggested mapping: {old} -> {new}")
    print("audit is read-only; run init only after reviewing the proposed structure")
    return 0


def command_sync(current: Path, source: Path) -> int:
    if not source.is_dir():
        print(f"error: sync source bundle does not exist: {source}", file=sys.stderr)
        return 1
    _, _, current_files = load_bundle_manifest(current)
    _, _, source_files = load_bundle_manifest(source)
    differences = False
    for relative in sorted({"manifest.toml", *current_files, *source_files}):
        current_path = current / relative
        source_path = source / relative
        old = current_path.read_text(encoding="utf-8").splitlines(keepends=True) if current_path.is_file() else []
        new = source_path.read_text(encoding="utf-8").splitlines(keepends=True) if source_path.is_file() else []
        diff = list(
            difflib.unified_diff(old, new, fromfile=str(current_path), tofile=str(source_path))
        )
        if diff:
            differences = True
            sys.stdout.writelines(diff)
    if not differences:
        print("docctl bundle is already identical to the supplied source")
        return 0
    print("sync is read-only; review the diff and update explicitly")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="repository root; defaults to the script parent")
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="initialize a target repository without overwriting files")
    init.add_argument("--target", type=Path, default=Path.cwd())
    init.add_argument("--profile", default="core", help="comma-separated profiles")
    new = subparsers.add_parser("new", help="create a managed document")
    new.add_argument("kind", choices=tuple(TYPE_DIRECTORIES))
    new.add_argument("--title", required=True)
    new.add_argument("--owner", default="project")
    subparsers.add_parser("index", help="generate managed indexes")
    subparsers.add_parser("check", help="run read-only structural checks")
    subparsers.add_parser("format", help="format configured Markdown paths")
    subparsers.add_parser("verify", help="run structural, format and rumdl checks")
    subparsers.add_parser("report", help="report documentation inventory and advisory metrics")
    subparsers.add_parser("audit", help="read-only audit of an existing repository")
    subparsers.add_parser("doctor", help="check local prerequisites and configuration")
    sync = subparsers.add_parser("sync", help="show a read-only diff against another docctl bundle")
    sync.add_argument("--source", type=Path, required=True)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    script_root = Path(__file__).resolve().parents[1]
    root = (args.root or script_root).resolve()
    try:
        if args.command == "init":
            profiles = tuple(value.strip() for value in args.profile.split(",") if value.strip())
            return command_init(args.target, profiles)
        if args.command == "audit":
            return command_audit(root)
        if args.command == "sync":
            return command_sync(BUNDLE_ROOT, args.source.resolve())
        config = load_config(root)
        if args.command == "new":
            return command_new(config, args.kind, args.title, args.owner)
        if args.command == "index":
            return command_index(config)
        if args.command == "check":
            return command_check(config)
        if args.command == "format":
            return run_rumdl(config, "fmt")
        if args.command == "verify":
            return command_verify(config)
        if args.command == "report":
            return command_report(config)
        if args.command == "doctor":
            return command_doctor(config)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    parser.error(f"unhandled command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
