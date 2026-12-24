# Editor chat — one conversation drives the whole editor

Status: concept, not started
Owner: Maciej
Related: `../../Arc_PRD.md` (Phase A), `../../AGENTS.md`
Reference: TypeSafe AI — System One models & Jev, https://typesafe.ai/blog/introducing-system-one-models-and-jev

---

## 1. Why this exists

Two reasons, and they are different:

1. **Product.** An editor should be drivable by language — not "AI generates a house",
   but a conversation that steers the same operations a mouse would, undoably.
2. **Portfolio.** A real, benchmarked four-way comparison of how to resolve intent:
   hand-written rules, a System One model (Jev), a small local LLM, and a frontier LLM.
   The post's claim is narrow and provable: *calibrated confidence is what makes
   escalation possible, and string models don't have it.*

---

## 2. The problem

Natural language is unbounded; an editor is a finite set of typed operations. The whole
job is turning one into the other **without ever letting a language model touch state**.

Failure modes to design against:

- **Silent wrong action.** "Delete the wall" removes a structural wall. Worse than failing.
- **Latency cliff.** Every request going to a hosted model makes the editor feel dead.
- **Unmeasurable trust.** If the model won't tell you when it's in its bad 5%, you
  cannot automate the decision — you can only suggest it.

---

## 3. Architecture: one command bus, four resolvers

```
utterance ─► ROUTER ─► R0 rules        (µs,     free,  explainable)
                 │  ├─► R1 Jev          (100ms,  ~free, typed + calibrated)
                 │  ├─► R2 small LLM    (1s,     local, strings→schema)
                 │  └─► R3 frontier LLM (2–10s,  $,     strings→schema)
                 │
                 └──► Command ──► Command bus ──► Editor state
                                    └──► undo log / replay
```

**The command bus is the whole design.** Chat emits the *same typed commands* the
toolbar buttons emit. Nothing else. That buys testability, undo, replay, and a
benchmark harness almost for free.

```ts
type Command =
  | { kind: "wall.setThickness"; wallId: Id; mm: number }
  | { kind: "opening.move"; openingId: Id; dx: number; dy: number }
  | { kind: "room.split"; roomId: Id; line: Segment; label?: string }
  | { kind: "sheet.export"; sheetId: Id; format: "pdf" | "svg" }
  | { kind: "ask.clarify"; question: string; options: string[] };

type Resolution = {
  command: Command | null;
  confidence: number;      // 0..1, calibrated where the resolver supports it
  resolver: "R0" | "R1" | "R2" | "R3";
  rationale?: string;      // shown in UI, never trusted blindly
};
```

Non-negotiable rules:

- **Resolvers return commands, never mutations.**
- **Every command is idempotent** and carries its own undo description.
- **Destructive commands need a high-confidence slot match.** No fuzzy deletes.
- **The resolver shows its work.** UI displays *"understood as: move door 300 mm west"*.
  Trust comes from legibility, not accuracy.
- **One definition per quantity** — units, tolerances, ids live in one module.

---

## 4. The four resolvers

### R0 — hand-written rules

Tokenise → normalise units and synonyms → match a declarative intent table → fill slots
from a gazetteer of ids/names in the document.

- µs, free, fully explainable, fully testable.
- Wins on the 60–80% of utterances that are formulaic ("thicker", "export", "level 2").
- Loses on paraphrase, multi-clause, and prose-only references.
- Confidence here is not statistical — it's a rule match. Treat as `1.0` or `0.0`.

### R1 — Jev (System One model)

Unstructured state in, **typed probabilistic decisions out**. All outputs sampled in
parallel, so 70–500 ms end-to-end; input ~$0.042/MTok, output free; **structurally
cannot produce a type error**, and every answer comes with calibrated confidence.

- Wins on: the long tail of formulaic-but-paraphrased requests, multi-slot extraction,
  "which wall did they mean" — at editor speed.
- The calibrated confidence is the point: it feeds the escalation policy directly.
- Loses on: nothing? It gives up string generation — so it cannot explain, summarise,
  or converse. That is a feature: it means it can't be talked into inventing a command.

### R2 — small local LLM (≤4B, quantised, grammar-constrained)

The control condition. Runs beside the app, output constrained to the command schema,
so values can be wrong but structure can't.

- ~2–4 GB one-time, 100 ms–1 s, offline, private.
- Wins on: nothing that R1 doesn't, except *no network dependency* and no per-call cost.
- Loses on: overconfidence, and it will still produce plausible-but-wrong slot values
  with no usable signal about which. **Include it to prove that point.**

### R3 — frontier LLM

- Wins on: ambiguity, correction, chained multi-intent, and *talking* — "explain what
  I should do next", "why did that fail". Strings are the product here.
- Loses on: latency, cost, and calibrated confidence. It is also the tier most likely
  to be confidently wrong.

### Escalation policy (the actual contribution)

Cheap features first — utterance length, in-vocabulary slot density, whether R0's top-2
scores are close — then a **confidence threshold per command class**:

```
destructive (delete, move structural, bulk edit):  escalate unless ≥ 0.95
mutating     (thickness, split, place):            act at ≥ 0.80
read-only    (query, measure, export):             act at ≥ 0.60
unknown      (never seen):                         go straight to R3, or ask
```

Every resolution logs its tier, confidence and outcome. That log is the benchmark, and
the policy is tunable from it — which is the difference between a demo and a system.

---

## 5. Benchmark plan (the value-add)

**Corpus.** 300 utterances written *before* the resolvers, not after:

| Bucket | n | Example |
|---|---|---|
| Formulaic | 120 | "wall thickness 200" |
| Paraphrase | 80 | "make that wall a bit beefier" |
| Multi-intent | 50 | "thicken this wall and move the door 30cm left" |
| Ambiguous | 30 | "delete the wall" (which one?) |
| Out-of-scope | 20 | "make it prettier" |

Each item: gold command, or gold `ask.clarify`. Written the way you'd actually talk,
typos included.

**Configurations.** R0, R1, R2, R3, and the cascade — same corpus, same machine,
same schema.

**Metrics.**

| Metric | Why it matters |
|---|---|
| Exact-command accuracy (all slots) | the headline |
| **Destructive-error rate** | the only number that matters for trust |
| Type/schema failure rate | expected 0 for R1 by construction — *measure* R2/R3 and show the gap |
| **Calibration (reliability curve + ECE)** | does 0.9 confidence mean 90% correct? |
| Correct deferral rate | asking when it should |
| p50/p95 latency, cold and warm | editor feel |
| Cost per 1,000 utterances | the business case |
| Escalation rate (cascade) | how much work the cheap tier really absorbs |

Report a Pareto frontier: accuracy vs latency vs cost.

**Honesty rules.**

- If R0 beats R1 on the formulaic bucket, say so loudly.
- If R1's confidence turns out *not* calibrated on this corpus, publish that — it's the
  most interesting result you could get, and it's what makes the post credible.
- Show at least one failure per tier.

---

## 6. Phases

| Phase | Deliverable | Done when |
|---|---|---|
| P0 | Command bus + 20 commands + undo log, **no language at all** | Buttons drive everything through the bus |
| P1 | R0 intent table + slot filling + clarify | 70%+ on formulaic |
| P2 | R1 Jev integration, typed decisions, confidence plumbed through | 70%+ on paraphrase, p95 < 600 ms |
| P3 | R2 local control + R3 frontier + cascade + full benchmark | Pareto table on all 300 |
| P4 | Post + interactive demo | A stranger drives the editor in 60 s |

P0 is the real work and it is boring on purpose. Everything after is measurable.

---

## 7. What this must not become

- An LLM writing code that runs against the model. Ever.
- A chat panel that is the only way to do something. Every command has a button.
- A benchmark on 20 hand-picked examples.
- A demo that hides the failure cases. The ambiguities are the interesting part.
- A comparison that ignores cost. "Frontier model is more accurate" is not a finding.
