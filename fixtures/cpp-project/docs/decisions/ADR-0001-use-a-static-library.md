# Use A Static Library

- Type: `decision`
- ID: `ADR-0001`
- Status: `accepted`
- Date: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `library`
- Supersedes: `none`
- Superseded-By: `none`
- Amends: `none`
- Amended-By: `none`

## Context

The fixture needs a minimal C++ target.

## Decision

Use a CMake library with a public header.

## Alternatives

An executable target would add an irrelevant application boundary.

## Consequences

Documentation checks remain independent from CMake execution.
