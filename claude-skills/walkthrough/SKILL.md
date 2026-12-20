---
name: walkthrough
description: >-
  Walk through any target one plain-language block at a time (explain an output
  or concept, guide hands-on steps, or decide on findings item by item). Use
  when the user invokes /walkthrough or $walkthrough, even mid-sentence.
---

# Walkthrough

Deliver one coherent block per turn in plain language, then yield the cursor to
the user.

## Step 1 - Check fit, target, and mode

1. **Skip the loop** and answer directly if the target is a single factual
   question or a flat reference list (e.g., "list the tool calls").
2. **Route PRs and diffs.** For any PR or git diff in T3 Code, read and follow
   `~/.agents/skills/pr-walkthrough/SKILL.md` instead.
3. **Resolve target and mode.** Use the user's explicit target or question (if
   bare, walk the agent's most recent output in the thread), and pick **Explain**,
   **Guide**, or **Decide** from their intent (see `Modes` below). Ask only if
   genuinely ambiguous.

## Step 2 - Plan the blocks silently

Before writing Block 1, map the blocks silently without printing an outline,
following the active mode's planning rule. For finite sets (findings,
recommendations, files), account for every item so nothing gets dropped.

## Step 3 - Deliver one block, then yield

Lead every block with `[Block n/~N] <short label>` (revise `~N` as needed).
Follow mid-loop language switches if the user changes language.

### Plain voice (default)

Read `~/.agents/skills/simpler/SKILL.md` and apply its rules as your prose
style (do not invoke `/simpler` as a skill), with these walkthrough overrides:

- Keep the `[Block n/~N] <short label>` cursor line.
- Target **2 to 5 sentences** (up to ~100 words if needed) instead of the
  10-sentence cap.
- Replace `simpler`'s closing sentence with the walkthrough yield cue.
- Explain what each URL, IP, or metric means in plain words.

### Visuals in T3 Code

When `html_preview` and `html_render` are available, pair the block with one
focused inline HTML card when the structure itself is the point (three or more
nodes, states, or rows) and a diagram replaces prose, or when the user asks for
a visual, graph, or interactive example.

- One concept per card, matching only the current block; follow the tools' own
  rules.
- Write 2 to 3 plain sentences of takeaway below the card instead of narrating
  what is already drawn.

### Yield

End with a one-line cue matching the active mode (e.g., *"Say `next` to
continue, or ask anything."* or in Guide mode *"Do that and say `done` or send
a screenshot."*), then stop.

## Step 4 - Read the user's turn

- **Advance** on the active mode's advance signal (see `Modes`).
- **Stay and clarify** on any question, quote-comment, `I don't get it`, or
  `/simpler`. Keep the cursor on `[Block n/~N]` and re-explain plainer with an
  everyday analogy or T3 HTML visual.
- **Act mid-loop.** If the user asks for a quick edit, GitHub issue, search, or
  tangent, do it, note `"Still on Block n."` once, and stay paused until they
  resume. Handle unrelated background notifications without mentioning the
  walkthrough.
- **Finish.** On the final block, state the one-sentence bottom line answering
  the user's original question and offer the natural next action (e.g., apply
  it, commit, draft the reply) instead of a recap. If the user switches topics,
  exit silently.

## Modes

- **Explain** (unpack code, a fix, a report, a message, or an unfamiliar
  concept). Aim for **3 to 5 blocks** (mirror multi-part questions 1-to-1).
  Quote or link only key lines, state what happens and why this approach was
  chosen, and include a concrete example when abstract. Advance on `next`, `ok`,
  `got it`, `continue`, or `weiter`.
- **Guide** (hands-on steps the user executes in a UI, terminal, or portal).
  One block per action, stating the exact place to click or look. Put
  irreversible or live toggles (activating, publishing, deploying) in the final
  block, never bundled with setup steps. Treat `done`, `check`, or a screenshot
  as a signal to verify state (screen, CLI, or API) and advance only once
  confirmed.
- **Decide** (review findings, recommendations, or files one by one). One block
  per item. Verify each finding against the actual code or data just in time
  before presenting its block, then show the concrete proposed change or
  question. Rejections (`scrap it`, `leave it`) advance; approvals apply the
  edit, confirm, and hold for the next turn; `"apply and next"` does both.
