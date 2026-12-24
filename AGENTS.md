# Arc — agent guidance

Source of truth: `Arc_PRD.md`. Start at Phase A (§0, §9).

## Hard rules

- **Never read anything about `the former employer` / `the former employer API` / the the former employer repos while
  working on Arc.** Clean-room project: own PRD, own schema, own engine. the former employer
  conventions (internal conventions) are out of scope and must not leak in.
- **Favor the most currently-used, learnable mainstream stack** ("learn it as we
  go") over minimal/niche — but only where it makes sense for a browser-based
  parametric CAD studio. See PREFERENCES.md ARC-1/ARC-2.
- Git is intentionally **not initialized yet** (explicit 2026-09-19 decision);
  do not `git init` unless asked.

## Testing

- See `agentic_testing.md` for how to run tests.
- Automated visual testing (Playwright) is **not** currently used — do not add
  it back without asking.
