# Use A Bounded Markdown Scanner

- Type: `decision`
- ID: `ADR-0002`
- Status: `accepted`
- Date: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `general-docs`
- Supersedes: `none`
- Superseded-By: `none`
- Amends: `none`
- Amended-By: `none`

## Context

General Docs must distinguish headings and links from examples without requiring every target repository to
install a Python Markdown package. A collection of unrelated regular expressions cannot correctly track code
fences or share parsing facts between structure and link checks.

## Decision

Use a bounded, line-oriented scanner for ATX headings, fenced and indented code, inline code, inline links,
and reference definitions. The scanner is an implementation boundary of `docctl`; it is not a new document
type or product-domain concept. Unsupported syntax is outside `docctl`'s structural facts and remains the
responsibility of `rumdl`; the scanner must not be advertised as full CommonMark support.

## Alternatives

A third-party CommonMark AST would cover more syntax but add a Python package dependency to every repository.
A Rust rewrite would require a binary distribution and upgrade system before it improved portability.

## Consequences

The tool remains standard-library-only and its supported Markdown subset is testable. If future documents need
syntax outside that subset or scanner complexity grows materially, a mature AST parser should replace this
decision through a superseding ADR rather than incremental regex expansion.
