# Runtime Architecture

- Type: `architecture`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `runtime`

## Purpose

Provide the fixture's minimal runtime boundary.

## Boundaries

The library owns only the `answer` function.

## Interfaces

The crate exports `answer() -> u8`.

## Data Flow

The caller invokes the pure function and receives a value.

## Invariants

The function has no side effects.

## References

See [ADR-0001](../decisions/ADR-0001-use-a-library-crate.md).
