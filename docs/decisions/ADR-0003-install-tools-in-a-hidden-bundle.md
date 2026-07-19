# Install Tools In A Hidden Bundle

- Type: `decision`
- ID: `ADR-0003`
- Status: `accepted`
- Date: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `general-docs`
- Supersedes: `none`
- Superseded-By: `none`
- Amends: `none`
- Amended-By: `none`

## Context

Root directories named `templates`, `profiles`, and `scripts` commonly belong to the host project. Installing
General Docs into those locations can silently skip assets or collide with unrelated tooling.

## Decision

Install the complete runtime bundle under `.docctl/`, including the CLI, manifest, profiles, and templates.
The General Docs source repository may keep a small `scripts/docctl.py` development launcher, but initialized
projects invoke `.docctl/docctl.py` directly.

## Alternatives

Keeping root-level assets with conflict checks preserves the original layout but retains unnecessary namespace
pressure. A schema version bump was rejected because installation layout does not change managed Markdown.

## Consequences

Initialization can preflight one owned namespace and validate the bundle as a unit. Tool upgrades compare the
whole manifest-defined bundle. Because there are no downstream adopters, no legacy layout or migration command
is retained.
