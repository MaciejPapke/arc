# Arc — agent guidance

Source of truth: `Arc_PRD.md`. Start at Phase A (§0, §9).

## Hard rules

- **Never read anything from the former employer's repositories while working on
  Arc.** Clean-room project: own PRD, own schema, own engine. Former-employer
  conventions are out of scope and must not leak in.
- **Favor the most currently-used, learnable mainstream stack** ("learn it as we
  go") over minimal/niche — but only where it makes sense for a browser-based
  parametric CAD studio. See `~/.claude/PREFERENCES.md` ARC-1/ARC-2.
- **Repo status (2026-12-25):** git is initialized on `main` with origin
  `https://github.com/MaciejPapke/arc` — **private**, chambered until the
  employment exit. The Worker `arc.maciejpapke.workers.dev` is deleted (404). Do not make
  the repo public, push to a public remote or deploy without asking; relaunch
  steps are in `README.md`.

## Testing

- See `agentic_testing.md` for how to run tests.
- Automated visual testing (Playwright) is **not** currently used — do not add
  it back without asking.
