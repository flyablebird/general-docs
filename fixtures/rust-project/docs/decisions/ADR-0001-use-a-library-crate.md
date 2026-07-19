# Use A Library Crate

- Type: `decision`
- ID: `ADR-0001`
- Status: `accepted`
- Date: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `runtime`
- Supersedes: `none`
- Superseded-By: `none`
- Amends: `none`
- Amended-By: `none`

## Context

The fixture needs a minimal Rust target.

## Decision

Use a library crate with no dependencies.

## Alternatives

A binary target would add an irrelevant executable boundary.

## Consequences

Documentation checks remain independent from Cargo execution.
