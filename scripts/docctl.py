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
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote


TOOL_VERSION = "0.1.0"
SCHEMA_VERSION = 1

PROFILE_TYPES = {
    "core": ("architecture", "spec", "decision", "guide", "reference"),
    "execution": ("work", "status", "roadmap"),
    "debt": ("debt",),
}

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
INLINE_LINK_RE = re.compile(
    r"!?\[[^\]\n]*\]\((<[^>\n]+>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\)"
)
REFERENCE_LINK_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(<[^>]+>|\S+)", re.MULTILINE)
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


def load_config(root: Path) -> Config:
    path = root / "docs-system.toml"
    if not path.is_file():
        raise ValueError(f"missing configuration: {path}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    schema_version = data.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        raise ValueError(
            f"unsupported schema_version {schema_version!r}; expected {SCHEMA_VERSION}"
        )
    profiles = tuple(data.get("profiles", ()))
    unknown = sorted(set(profiles) - PROFILE_TYPES.keys())
    if unknown:
        raise ValueError(f"unknown profiles: {', '.join(unknown)}")
    enabled_types = frozenset(kind for profile in profiles for kind in PROFILE_TYPES[profile])
    docs_value = data.get("docs_root", "docs")
    docs_path = Path(docs_value)
    if docs_path.is_absolute() or ".." in docs_path.parts:
        raise ValueError("docs_root must be a repository-relative path")
    mode = data.get("mode", "enforced")
    if mode not in {"advisory", "enforced"}:
        raise ValueError("mode must be advisory or enforced")
    format_data = data.get("format", {})
    report_data = data.get("report", {})
    return Config(
        root=root,
        docs_root=(root / docs_path).resolve(),
        mode=mode,
        profiles=profiles,
        enabled_types=enabled_types,
        tool_version=str(data.get("tool_version", "")),
        rumdl_min_version=str(data.get("rumdl_min_version", "0.2.37")),
        format_paths=tuple(format_data.get("paths", ("README.md", "docs"))),
        max_document_lines=int(report_data.get("max_document_lines", 500)),
        stale_work_days=int(report_data.get("stale_work_days", 90)),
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
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return None, [Issue(relative, "file must be UTF-8")]
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        return None, [Issue(relative, "first line must be a non-empty H1 title")]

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

    headings = tuple(
        match.group(2).strip()
        for line in lines
        if (match := HEADING_RE.fullmatch(line)) and len(match.group(1)) == 2
    )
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
        (line_index, match.group(2).strip())
        for line_index, line in enumerate(lines)
        if (match := HEADING_RE.fullmatch(line)) and len(match.group(1)) == 2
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
            candidate = (config.root / target).resolve()
            if not candidate.is_relative_to(config.root.resolve()):
                issues.append(Issue(document.relative, f"Formal-Docs target escapes repository: {target}"))
            elif not candidate.is_file():
                issues.append(Issue(document.relative, f"Formal-Docs target does not exist: {target}"))
    return issues


def markdown_without_code(text: str) -> str:
    output: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.lstrip()
        marker = stripped[:3]
        if fence:
            if stripped.startswith(fence):
                fence = None
            output.append("")
            continue
        if marker in {"```", "~~~"}:
            fence = marker
            output.append("")
            continue
        output.append(re.sub(r"`[^`\n]*`", "", line))
    return "\n".join(output)


def heading_anchors(path: Path) -> set[str]:
    counts: dict[str, int] = {}
    anchors: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = HEADING_RE.fullmatch(line)
        if match is None:
            continue
        heading = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", match.group(2))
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
    clean = markdown_without_code(text)
    targets = [match.group(1) for match in INLINE_LINK_RE.finditer(clean)]
    targets.extend(match.group(1) for match in REFERENCE_LINK_RE.finditer(clean))
    return targets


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
        "This file is generated by `python3 scripts/docctl.py index`. Do not edit it manually.",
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
        if " " in link:
            link = f"<{link}>"
        lines.append(
            f"| {document.fields.get('ID', '')} | {document.fields.get('Status', '')} | "
            f"{document.fields.get(date_field, '')} | [{document.title}]({link}) |"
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
    executable = shutil.which("rumdl")
    if executable is None:
        return None, "rumdl is not installed or not on PATH"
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
    print(f"docctl: {TOOL_VERSION}; schema: {SCHEMA_VERSION}; environment ready")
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


def template_text(config: Config, kind: str) -> str:
    path = config.root / "templates" / f"{kind}.md"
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
    content = template_text(config, kind)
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

[format]
paths = ["README.md", "AGENTS.md", "docs", "templates"]

[report]
max_document_lines = 500
stale_work_days = 90
'''


def profile_readme(name: str) -> str:
    title = name.replace("-", " ").title()
    return f"# {title}\n\nThis directory is managed by General Docs.\n"


def command_init(source_root: Path, target: Path, profiles: tuple[str, ...]) -> int:
    target = target.resolve()
    unknown = sorted(set(profiles) - PROFILE_TYPES.keys())
    if unknown:
        print(f"error: unknown profiles: {', '.join(unknown)}", file=sys.stderr)
        return 1
    if (target / "docs-system.toml").exists():
        print("error: docs-system.toml already exists; init never overwrites it", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)
    (target / "docs-system.toml").write_text(config_template(profiles), encoding="utf-8")
    rumdl_path = target / ".rumdl.toml"
    if not rumdl_path.exists():
        rumdl_path.write_text(RUMDL_TEMPLATE, encoding="utf-8")
    else:
        print("warning: existing .rumdl.toml retained; merge General Docs rules manually")
    gitignore = target / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(".rumdl_cache/\n__pycache__/\n*.py[cod]\n", encoding="utf-8")
    elif ".rumdl_cache/" not in gitignore.read_text(encoding="utf-8"):
        print("warning: add .rumdl_cache/ to the existing .gitignore")

    scripts_dir = target / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    destination = scripts_dir / "docctl.py"
    source_script = Path(__file__).resolve()
    if not destination.exists() and destination.resolve() != source_script:
        shutil.copyfile(source_script, destination)

    for asset_dir in ("templates", "profiles"):
        source = source_root / asset_dir
        destination_dir = target / asset_dir
        if source.is_dir() and not destination_dir.exists():
            shutil.copytree(source, destination_dir)

    docs_root = target / "docs"
    docs_root.mkdir(parents=True, exist_ok=True)
    docs_readme = docs_root / "README.md"
    if not docs_readme.exists():
        docs_readme.write_text(
            "# Documentation\n\nCode and tests are runtime truth. Active work documents govern "
            "implementation intent; formal documents describe stable facts.\n",
            encoding="utf-8",
        )
    enabled_types = {kind for profile in profiles for kind in PROFILE_TYPES[profile]}
    for kind, directory in TYPE_DIRECTORIES.items():
        if kind not in enabled_types:
            continue
        path = docs_root / directory
        path.mkdir(parents=True, exist_ok=True)
        readme = path / "README.md"
        if not readme.exists():
            readme.write_text(profile_readme(directory), encoding="utf-8")
    if "roadmap" in enabled_types:
        roadmap = docs_root / "roadmap.md"
        if not roadmap.exists():
            template = (target / "templates" / "roadmap.md").read_text(encoding="utf-8")
            template = template.replace("@DATE@", dt.date.today().isoformat()).replace("@OWNER@", "project")
            roadmap.write_text(template, encoding="utf-8")
    initialized = load_config(target)
    result = command_index(initialized)
    print(f"initialized General Docs in {target}")
    return result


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
    if not source.is_file():
        print(f"error: sync source does not exist: {source}", file=sys.stderr)
        return 1
    old = current.read_text(encoding="utf-8").splitlines(keepends=True)
    new = source.read_text(encoding="utf-8").splitlines(keepends=True)
    diff = list(difflib.unified_diff(old, new, fromfile=str(current), tofile=str(source)))
    if not diff:
        print("docctl is already identical to the supplied source")
        return 0
    sys.stdout.writelines(diff)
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
    sync = subparsers.add_parser("sync", help="show a read-only diff against another docctl script")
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
            return command_init(script_root, args.target, profiles)
        if args.command == "audit":
            return command_audit(root)
        if args.command == "sync":
            return command_sync(Path(__file__).resolve(), args.source.resolve())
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
