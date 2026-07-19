# Library Architecture

- Type: `architecture`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `library`

## Purpose

Provide the fixture's minimal C++ library boundary.

## Boundaries

The library owns only the `answer` function.

## Interfaces

The header exports `int answer()`.

## Data Flow

The caller invokes the pure function and receives a value.

## Invariants

The function has no side effects.

## References

See [ADR-0001](../decisions/ADR-0001-use-a-static-library.md).
