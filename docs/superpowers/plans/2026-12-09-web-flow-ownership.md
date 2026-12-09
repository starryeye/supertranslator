# Bounded Web Flow Ownership Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent unwrapped prose in a large web container from making its whole subtree one translation target.

**Architecture:** Normalize only independently owned inline runs inside mixed flow containers. Use the existing segment marker and assembly contracts; the preformatted verifier independently derives allowed owner positions from the same source and rejects other DOM changes.

**Tech Stack:** Python 3.11+, BeautifulSoup, pytest.

**Spec:** [Bounded web flow ownership](../specs/2026-12-09-web-flow-ownership-design.md).

## Global Constraints

Keep the 12,000-character cap; preserve existing nested list/table owners, IDs, links, literal content, and rendered source order. Preserve existing review evidence and do not rewrite original captures or published outputs. No package, release, or deployment changes.

## Review Focus

- Containers with only inline prose retain their existing behavior.
- Sibling inline runs around block elements remain ordered and independently translated.
- Inline code and ID-bearing links keep their bytes and targets.
- Mixed inputs with preformatted provenance verify only the correctly derived shape; arbitrary extra markup is rejected.
- Already-bound preformatted extractions still verify under the original derived shape.

## Task 1: Isolate mixed flow content

**Files:** `src/supertranslator/extract.py`, `src/supertranslator/preformatted_projection.py`, `src/supertranslator/preformatted_runtime.py`, `tests/test_extract.py`, `tests/test_assemble.py`, and `tests/test_preformatted_projection.py`.

**Interface:** `_isolate_mixed_flow_runs(soup: BeautifulSoup, attribute_targets: set[int]) -> set[int]` creates neutral inline owners and returns their object identities. The owner selector optionally accepts those identities, without accepting any source-supplied marker as authority.

- [ ] Write `test_mixed_flow_owner_does_not_exceed_zone_budget` with a nested linked TOC, a `main` with 450 small sections and separately owned direct prose, and a short inline-only container. Assert successful 12,000-character planning, exact ordered IDs, a bounded acknowledgment target, unchanged list ownership, and no wrapper in the inline-only container.
- [ ] Write `test_assembly_preserves_mixed_flow_ownership` for inline code/links, multiple local runs and unchanged literal/title anchors; `test_projection_binds_mixed_flow_extraction_shape` for newly derived owners, valid legacy shapes and rejected arbitrary markup; `test_genuinely_oversized_paragraph_still_fails_planning` for the unchanged cap.
- [ ] Run `pytest tests/test_extract.py tests/test_assemble.py tests/test_preformatted_projection.py -k 'mixed_flow or genuinely_oversized'`. Observe the new regression fail specifically on the generated oversized flow owner; the oversized independent paragraph must still be rejected.
- [ ] Implement deterministic wrapping only where real mixed block content would otherwise give an outer flow container ownership. Reuse existing ownership, protection, attribute, and assembly logic. Independently replay marked extraction shape in preformatted verification, selecting legacy only when its exact observed shape and marker mapping match.
- [ ] Run targeted tests and the relevant web suite. Use a scratch copy of the existing WebAuthn editorial input; verify the over-limit target disappears, all old source IDs and literals remain, and the unchanged cap produces exact zone coverage.
- [ ] Commit the scoped code/tests/docs in project style and push that commit to the current feature branch, subject to existing branch ownership and history.
