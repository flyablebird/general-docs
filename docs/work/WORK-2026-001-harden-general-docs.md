# Harden General Docs

- Type: `work`
- ID: `WORK-2026-001`
- Status: `completed`
- Created: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `general-docs`
- Formal-Docs: `docs/architecture/document-system.md, docs/specs/document-schema.md, docs/reference/cli.md`
- Retirement: `user-decision`

## Goal

Make the initial General Docs design safe to install and reliable across language-independent repositories.

## Scope

Cover repository path boundaries, hidden bundle installation, managed-document contracts, Markdown scanning,
generated indexes, tests, and formal documentation.

## Acceptance Criteria

All writes remain inside the selected repository, invalid formalization is rejected, initialization is
recoverable, Rust and C++ fixtures use identical rules, and the full verification suite passes.

## Implementation Log

Moved the runtime, templates, and profile definitions into `.docctl/`; kept the source development
launcher at `scripts/docctl.py`. Added strict configuration and repository-path validation, rollback-aware
initialization, bundle manifests and drift checks, the bounded Markdown scanner, managed Formal-Docs
validation, and escaped index generation.

## Verification

Verified with 22 unit/integration tests, direct bundle `verify`, bundle `sync`, `doctor`, `git diff --check`,
and rumdl formatting and lint checks.

## Open Items

No implementation open items remain. Human review of the new bundle layout and ADRs is still owned by the user.

## Formalization

The affected architecture, schema, CLI reference, adoption guide, and ADR will be synchronized.

## Retirement

Only the user decides when this work record may be removed.
