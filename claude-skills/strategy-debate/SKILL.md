---
name: strategy-debate
description: Multi-round strategy debate across the Arena model roster via T3 Code delegate_task. Use when the user runs "/strategy-debate", or explicitly asks to debate/discuss a strategic or business decision across models (e.g. marketing vs SEO vs features, pricing, growth priorities). NOT for code review and NOT for ordinary strategy chats that don't mention bringing in other models.
argument-hint: "<strategic question> [rounds=N] [roster overrides]"
---

# Strategy Debate

Hold a multi-round debate about a strategic or business question across the Arena model roster via T3 Code's `delegate_task`. Ends with a synthesis of agreements, disagreements, a concrete recommendation, and the evidence that would settle open disputes.

Strategy debate runs in T3 Code, where `delegate_task` reaches other providers. Anywhere else, say that it can't run here and stop.

## Roster

Read the `## Seats` table in `~/.agents/skills/arena/SKILL.md` for the canonical model roster (`providerInstanceId`, `model`, `options`). Any roster or effort override the user writes into the call replaces the matching rows for that run. A seat keeps its letter and model across every round.

## Argument Parsing

- `rounds=N` anywhere in the args sets the total number of rounds (default 2, cap 5). If the user asks for more than 5 rounds, push back once.
- Everything else (minus any roster overrides) is the strategic question. If no question was given, ask for one and stop.

## Phase 1: Context Brief

Before delegating, gather real facts so the seats don't argue from vibes:

- If inside a project repo, pull the relevant business docs (business facts, pricing, marketing docs, anything the question touches). Include concrete numbers where cheaply available; do not launch a research project.
- Condense into a **context brief of max 300 words** covering what the product is, current stage, relevant metrics and constraints, and the decision to be made. Leave out which option you or the user lean towards.

## Phase 2: Round 1 (Blind Openings)

Call `orchestrator_capabilities`, then start every seat in one message with `delegate_task`, `role: "research"`, `title: "strategy <letter> r1"`, the seat's `target`, and this task (`<N>` is the number of seats):

```
You are one of <N> sharp, skeptical business strategists in a structured debate about a strategic decision. Nobody has seen another strategist's answer yet. The founder will read all sides and decide. This is read-only work and your reply is your only output.

CONTEXT BRIEF:
{CONTEXT_BRIEF}

QUESTION UNDER DEBATE:
{QUESTION}

Your task this turn:
1. State your own honest recommendation on the question (you may reject the framing or propose an unlisted option).
2. Give 3-5 numbered arguments grounded in the brief or files you check in the repo (read-only). Mark unchecked claims as assumptions.
3. Name the biggest risk of your own recommendation.
Keep it under 400 words. No pleasantries.
```

Read all openings and show a concise relay of each seat's position (labeled by model name) to the user. If every seat recommends the same thing with compatible assumptions, skip straight to Phase 4 and say so.

## Phase 3: Rounds 2..N (Rebuttals)

For each remaining round `K`:

1. If the user interjects between rounds, fold their message into every seat's prompt as `FOUNDER INPUT: ...`.
2. Start a fresh `delegate_task` per seat, all in one message, same `target` as round 1, `title: "strategy <letter> r<K>"`. Pass the previous round's answers verbatim under anonymized seat letters (`Seat A`, `Seat B`, ...) without model names.

Middle-round task:

```
CONTEXT BRIEF:
{CONTEXT_BRIEF}

QUESTION UNDER DEBATE:
{QUESTION}

This is round <K> of <TOTAL_ROUNDS> of a <N>-seat strategy debate. You are seat <X>. This is read-only work and your reply is your only output.

Your previous turn:
<SEAT X PREVIOUS TURN>

<EVERY OTHER SEAT'S PREVIOUS TURN, each under "Seat <letter>:">

<FOUNDER INPUT, omitted if none>

Attack the weakest points in the other positions with specific counterarguments, concede what survives, and sharpen your recommendation. Keep it under 350 words.
```

Final-round task: replace the last paragraph with:

```
This is the final round. Give your closing statement: what you concede, what you still dispute and why, your single concrete recommendation, and what evidence would change your mind. Keep it under 300 words.
```

Relay each seat's round output under its model name before starting the next round.

## Phase 4: Synthesis

After the final round, write the synthesis yourself, attributing every claim honestly to the model behind it and linking each seat's thread:

- **Agreed** holds what the models converged on.
- **Disputed** holds each remaining disagreement with the strongest case per side.
- **Joint recommendation** states the concrete next steps, flagged as unanimous or split (if split, name which model backs what).
- **Evidence to collect** lists the concrete data that would settle the disputed points.

## Failure Handling

Retry an errored delegate once. A seat that still fails or whose model is unavailable stays empty for the run, and the final reply names it. Two seats are a debate; with one seat left, report what happened and stop.
