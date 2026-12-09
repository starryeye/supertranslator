# Bounded web flow ownership

## Problem

WebAuthn Level 3's table of contents already has separate targets. The 83,886-character target is `main`: a single unwrapped acknowledgment makes the flow container an owner, and its payload then includes thousands of protected descendants. A portable 450-section fixture produces the same failure. The zone planner is correctly enforcing its 12,000-character cap.

## Decision

Isolate an otherwise container-owned run of bare text and adjacent inline content when it sits alongside independent block content. Use a neutral inline element at the original location as the existing extraction marker owner; do not introduce a separate translation protocol. The same rules must apply to ordinary capture and preformatted extraction. The preformatted verifier must prove the complete expected normalized shape and exact ownership, without trusting wrapper markup supplied by input. A previously bound extraction must continue to verify under its original shape.

The exact text, excluded regions, inline code, IDs, links, source order, and existing block owners are preserved. Nested lists, table row grouping, ordinary standalone inline text, and the normal 12,000-character cap are unchanged. Original captures and published outputs are not rewritten. Do not combine this fix with performance tuning, translation, release, or deployment.

## Alternatives

- Raising the cap sends entire container subtrees to translators and does not fix duplicate structural context.
- Special-casing the W3C selector, or discarding its text, leaves the generic ownership bug and changes coverage.
- Independent inline owners preserve existing proof machinery and fix the actual class of document without naming a website.

## Acceptance

The failing synthetic input plans successfully at 12,000 characters. Assembly preserves hierarchy, links, and exact code while translating the orphan text and each existing owner once. Plain and preformatted inputs, retained old approvals, and mismatching markup are regression-tested. Rerun the same versioned WebAuthn input in a scratch copy and report extraction and zone-planning results separately from translation.
