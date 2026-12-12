---
name: implement
description: Implement one or more GitHub issues end to end, each in its own worktree and branch, and prove the change instead of describing it. Use when the user runs /implement, says "implement #N", "do issue N", or hands over a list of issue numbers to work through unattended. Covers tests, a browser click-through with screenshots, a cross-model code review, a Codex Astra UI click-through, one commit and one PR per branch, and an HTML report in chat with the link and the steps to test. Never merges.
argument-hint: "<issue> [<issue>...]"
---

# Implement a GitHub issue, with proof

One issue = one branch `gh-N` = one worktree = one commit = one PR. The user reviews and merges the PR by hand. "Done" means the tests, the screenshots, the review verdict and the Codex UI report all say so, not that the code reads right. The deliverable is a running dev server plus a report telling the user where to click.

## Models

- **Implementation** uses whichever model and provider this skill was invoked with. When fanning out multiple issues via `t3_thread_launch`, do not switch model or provider unless the user explicitly asks.
- **Code review (step 5)** runs the `cross-review` skill (which uses the Arena model roster).
- **Browser click-through (step 6)** uses the latest GPT Astra on `codex` (`{ reasoningEffort: "high", serviceTier: "default" }`) via `delegate_task`.

## Worktree and layout

Read the repo's `t3.json` and `AGENTS.md` / `CLAUDE.md` for project-specific setup, dev server commands, Python/test commands, test accounts, and copy rules.

**In T3 Code** (when `t3_worktree_status` is available): T3 manages the worktree (`t3_thread_launch` with `workspaceStrategy` `{type: "worktree", branch: "gh-N", baseRef: "<default>", startFromOrigin: false}` runs the `Setup worktree` script from `t3.json` automatically). Never `git worktree add` by hand and never call `EnterWorktree`.

```
<worktree>/                        T3-managed checkout on gh-N
<main checkout>/scratchpad/implement/gh-N/
  evidence/                        screenshots and snapshots from the click-through, review report, codex report
  report.html                      the final report, rendered in chat
```

Evidence lives in the main checkout (`projectWorkspaceRoot` from `t3_worktree_status`), never inside the worktree, so it survives worktree cleanup after merge.

**Outside T3 Code**: use the fallback helper next to this file (`implement.sh new/serve/done <N>`) with `scratchpad/implement/gh-N/wt/`.

The issue's dev server keeps running after the run (on its own port, e.g. `8000+N` if configured in the repo's dev script) so the report's link works. The main checkout on port 8000 is never touched.

## Entry and fan-out

**In T3 Code**: call `t3_worktree_status` first.

- Attached to a worktree on `gh-N`: run the per-issue flow below in this thread.
- Not attached (running in the main checkout): launch one T3 thread per issue (even for a single issue) with `t3_thread_launch`, title `gh #N`, `workspaceStrategy` `{type: "worktree", branch: "gh-N", baseRef: "<default>", startFromOrigin: false}`, same `runtimeMode` and same model/provider as this session, message `/implement N`. Issues that touch the same views or templates run serially instead. Wait on each thread with `t3_thread_wait` (`untilDelegatedWorkSettled: true`, long `timeoutMs`), then reply with the thread links and PR URLs. Do not use `Agent` subagents for fan-out because they cannot call `delegate_task`.

**Outside T3 Code**: one issue runs in this session; several issues run one full session per issue.

## Per-issue flow

### 1. Read the issue

```bash
gh issue view N --comments
```

Restate the title and the acceptance criteria in two lines. The user's comments on the issue count as part of the spec. If the issue is ambiguous in a way that changes the implementation, stop and ask before touching code. Otherwise proceed under a stated assumption.

### 2. Dev server

- In T3 Code: the worktree is set up already. If `.env` or generated assets are missing, run the `Setup worktree` command from `t3.json` once. Start the `Dev` script from `t3.json` in the background.
- Outside T3 Code: run `implement.sh new N`, `cd wt/`, build any generated files once locally (restore them before committing if tracked), and start the server from `implement.sh serve N` in the background.

### 3. Implement

Follow the shape in the issue label:

- `bug`: use the `close-the-loop` skill if available. Red test first (failing with the reported bug), then the smallest fix, then green. The browser step of that skill is step 4 here.
- `enhancement` / `refactor` / `chore`: write focused tests alongside the change in the file that owns the feature.

While working, run the single test file. Run the fast test suite once at the end of this step, plus any project linter. Project rules (`AGENTS.md` / `CLAUDE.md`) apply as usual (analytics events, i18n, admin registration, whatever the repo demands).

### 4. Click through it yourself

Run `playwright-cli` with Firefox against the issue's local URL in its own session (`-s=gh-N`). Use any repo-required temp/socket env vars (e.g. `TMPDIR` and `PWTEST_SOCKETS_DIR` in sandboxed worktrees). Refs go stale after HTMX swaps, so snapshot again before acting. Drive the exact path from the issue the way a user would, plus the nearest thing that must still work. Screenshot every state that matters into `evidence/` with descriptive names (`01-open-tab-after-search.png`). An accessibility snapshot after each step is the ground truth, the screenshot is for the human.

Write `evidence/clickthrough.md` with the steps, what was seen, and the screenshot names. If the click-through finds a problem, go back to step 3. Close the session when done.

### 5. Cross-review

Run one round of the `cross-review` skill on `<base>..HEAD` with the worktree path as the repo:

```
/cross-review <base>..HEAD in <worktree path>
```

Save the report with its outcome lines as `evidence/review-round-1.md`. Fix confirmed `fix` findings, rerun the touched tests, and stop at this one round. Every `disagree` and `declined` id goes into the report's Open box with its one-line reason. Review findings are evidence, not orders; verify against the code before changing anything.

### 6. Browser click-through (Codex Astra)

Call `orchestrator_capabilities` if not already called in this thread, resolve the latest GPT Astra model on `codex`, and launch a Codex child with `delegate_task`:

- `target`: `{ providerInstanceId: "codex", model: "<latest GPT Astra>", options: { reasoningEffort: "high", serviceTier: "default" } }`
- `role`: `"review"`, `mode`: `"wait"`, `timeoutMs`: `1500000`
- `task`: `codex-brief.md` next to this file with all placeholders filled in from the issue and repo `AGENTS.md` / `CLAUDE.md`

The child uses T3's preview browser tools (`preview_open` with `reuseExistingTab=false`, `preview_snapshot`, `preview_act`, `preview_resize`) against the issue's port at desktop and phone width. It checks behaviour through the UI only, never code, and reports as `[blocker|should-fix|nit] <area>: <finding>` ending in `TOTALS:`.

Save the report as `evidence/codex-report.md`. Verify every blocker and should-fix against the live page or code before changing anything. Fix what survives and rerun the touched tests. No second round; leftovers go into the Open box.

### 7. Commit, push, PR

One commit per branch, amended if there already is one on `gh-N`. Message is one lowercase line ending in `(gh #N)` with no trailers or co-author lines. Confirm no generated/untracked build artifacts are in the diff.

```bash
git add -A && git commit -q -m "<line> (gh #N)"
git log --oneline <base>..HEAD     # exactly one line
git push -u origin gh-N            # force-with-lease after an amend
gh pr create --base <base> --head gh-N --title "<line> (gh #N)" --body-file -
```

PR body: `Closes #N`, then a **Bug.** paragraph (what the user saw, where, how it was reproduced), then a **Fix.** paragraph (what changed and why that shape, named files only where the reviewer has to go), then the numbered test steps with expected results, one line each for tests, review and Codex totals, and the Open items. In T3 Code, call `link_pull_request` with the PR URL.

### 8. Report

Copy `report-template.html` (next to this file) to `<main checkout>/scratchpad/implement/gh-N/report.html` and fill it in:

- Title line and a plain-words summary of what changed.
- Test it: the URL on the issue's port landing where the path starts, the login, and three to five numbered steps with expected results.
- Meta: branch and file count, tests, review verdict, Codex totals.
- Screenshots: two to four from `evidence/` with absolute paths and captions that say what to look at.
- Open: what is left, or "nothing".
- Review: the PR URL and its Files changed link.

In T3 Code, verify with `html_preview` then show inline with `html_render` (height from `contentHeight`); otherwise link the file. The chat reply under it adds only what the report does not say. Nothing is posted to the issue itself (merging the PR closes it). Outside T3 Code, remove the worktree with `implement.sh done N` only after the user says "merged" or "drop".

## Hard rules

- Push only `gh-N`. No merge, no `gh issue close`, nothing on the base branch.
- No production access, no outgoing emails, no payment-provider writes. If an issue needs any of those to verify, note it in Open and verify what can be verified locally.
- Report failing steps as failing with output, and skipped steps as skipped. Nothing is reported as done off a code-read.
