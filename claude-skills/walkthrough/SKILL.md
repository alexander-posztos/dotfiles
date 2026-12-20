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

## Step 1 - Check fit and pick mode

1. **Skip the loop** and answer directly if the target is a single factual
   question or a flat reference list (e.g., "list the tool calls").
2. **Route PR diffs.** If the target is a PR or large git diff in T3 Code, use
   `/pr-walkthrough` instead.
3. **Resolve the target.** Use the user's explicit target or question; if bare,
   walk the agent's most recent output in the thread. Ask only if genuinely
   ambiguous.
4. **Pick one mode** from the user's intent (do not ask unless ambiguous):
   - **Explain** to unpack code, a fix, a report, a message, or an unfamiliar
     concept.
   - **Guide** to walk the user through hands-on steps they execute in a UI,
     terminal, or portal.
   - **Decide** to review findings, recommendations, or files one by one so the
     user can accept, reject, or act on each.

## Step 2 - Plan the blocks silently

Before writing Block 1, map the full set of blocks silently without printing an
outline.

- Aim for **3 to 5 blocks** whenever the material allows it. If the user asked
  a multi-part question, mirror their sub-questions 1-to-1 as blocks.
- For finite sets (diffs, findings, recommendations, files), account for every
  item so nothing gets dropped at the end.
- In **Decide** mode, verify each finding against the actual code or data
  before presenting it.

## Step 3 - Deliver one block, then yield

Lead every block with `[Block n/~N] <short label>` (revise `~N` as needed).
Match the user's language, including mid-loop switches.

### Plain voice (default)

Write every block in the `simpler` voice (`~/.agents/skills/simpler/SKILL.md`)
while keeping the walkthrough cursor and tighter length:

- Lead with the core point in one short sentence.
- Write short, active sentences (one idea each, simple tenses).
- Define every unavoidable technical term in plain words in the same sentence,
  and avoid raw dumps of URLs, IPs, or dense metrics without explaining what
  they mean.
- Target **2 to 5 sentences** (up to ~100 words when a concrete example is
  needed). Reach for a concrete example or everyday analogy immediately when a
  concept is abstract or the user asks for one.
- Keep code, commands, file paths, and error text verbatim.

### Visuals in T3 Code

When `html_preview` and `html_render` are available, pair the block with one
focused inline HTML visual whenever the block explains a flow, architecture,
state transition, before/after comparison, or data/chart, or whenever the user
asks for a visual, graph, or interactive example.

- One concept per card, matching only the current block.
- Check with `html_preview`, pass the returned `contentHeight` to
  `html_render`, and follow the tool's theme and layout rules.
- Write 2 to 3 plain sentences of takeaway below the card instead of narrating
  what is already drawn.

### Mode-specific block shape

- **Explain.** Quote or link only the key lines, state what happens and why
  this approach was chosen, and include a concrete example when abstract.
- **Guide.** Give exactly **one** action and the exact place to click or look.
  Put irreversible or live toggles (activating, publishing, deploying) in the
  final block, never bundled with setup steps.
- **Decide.** Present one verified item and the concrete proposed change or
  question. Wait for the user's verdict. If they approve an edit, apply it and
  confirm in that turn; present the next item in the following turn unless they
  say "apply and next".

### Yield

End with a one-line cue matching the mode (e.g., *"Say `next` to continue, or
ask anything."* or in Guide mode *"Do that and say `done` or send a
screenshot."*), then stop.

## Step 4 - Read the user's turn

- **Advance** on `next`, `ok`, `got it`, `continue`, `weiter`, or a verdict
  (`leave it`, `scrap it`). In **Guide** mode, `done`, `check`, or a screenshot
  means verify the state (screen, CLI, or API) and advance only once confirmed.
- **Stay and clarify** on any question, quote-comment, `I don't get it`, or
  `/simpler`. Keep the cursor on the current block (`[Block n/~N]`) and
  re-explain plainer with a concrete example, analogy, or T3 HTML visual.
- **Act mid-loop.** If the user asks for a quick edit, GitHub issue, search, or
  tangent, do it, note `"Still on Block n."` once, and stay paused until they
  resume. When unrelated background notifications arrive, handle them without
  appending "paused at block n" footers.
- **Finish.** On the final block, state the one-sentence bottom line answering
  the user's original question and offer the natural next action (e.g., apply
  it, commit, draft the reply) instead of a recap. If the user switches topics,
  exit silently.
