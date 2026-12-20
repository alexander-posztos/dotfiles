---
name: pr-walkthrough
description: Block-by-block PR and diff walkthrough inside T3 Code with semantic chapters, verbatim inline HTML diffs, and a review ledger.
argument-hint: "[<PR#|URL> | <git-range> | uncommitted]"
disable-model-invocation: true
---

# PR Walkthrough

Walk the user through a PR or git diff **one logical block at a time** with verbatim inline diffs rendered via `html_render`. The user drives the cursor; you pace, explain, and collect their review notes without mutating the repo until asked.

Helper script: `python3 ~/.agents/skills/pr-walkthrough/pr_walkthrough.py`

## Step 1 - Resolve the target

Pick the first source that matches:

1. Explicit argument (`123`, PR URL, `main..HEAD`, `uncommitted`).
2. A PR linked to the current T3 thread (`list_thread_pull_requests`) or named earlier in the conversation.
3. The current branch's open PR (`pull_request_read` or `gh pr view --json number,url`).
4. The current branch diff against its base (`git merge-base <base> HEAD` -> `<base>...HEAD`), or working-tree changes if dirty on the default branch.
5. The repository's latest open PR (`gh pr list --limit 1 --json number,title,url`).

When reviewing a PR, call `read_pull_request_guide` once if available to reuse any already-cached structure; never trigger `write_pull_request_guides`.

## Step 2 - Cache the diff and build the chapter map

1. Run `prepare` to cache the verbatim patch and compact hunk index under `/tmp/pr-walkthrough/<id>/`:
   ```bash
   python3 ~/.agents/skills/pr-walkthrough/pr_walkthrough.py prepare --pr <num|url>
   # or --range <base>...HEAD | --uncommitted | --patch-file <path|->
   ```
2. Build `<cache_dir>/chapters.json` from `<cache_dir>/index.json` (plus PR title/body/commit subjects when available):
   - **Small diffs (<= 25 files):** read `index.json` directly and write `chapters.json`.
   - **Large diffs (> 25 files):** delegate a read-only subagent to inspect `index.json` (and peek at hunk headers or commit messages as needed) and return the grouped `chapters.json`, keeping the raw diff out of the main thread's context.
   - Order semantic chapters along the dependency chain (schema/types -> core logic -> wiring/views/API -> UI -> tests). Put mechanical/generated files (lockfiles, migrations, compiled assets, snapshots, pure renames) into a final chapter with `"mechanical": true`.
   - Split large chapters into sub-blocks targeting ~1-3 closely related files and ~150 changed lines each. For repetitive identical edits across many files, put 1-2 representative files in `files` and list the rest in `collapsed_files`. When one huge file spans multiple concerns, slice it with `{"path": "...", "hunks": [0, 2]}`.
3. Run `validate` and fix any missing or unknown files until it exits 0 (100% file coverage verified):
   ```bash
   python3 ~/.agents/skills/pr-walkthrough/pr_walkthrough.py validate <cache_dir>
   ```
4. **Turn 1 output (plain Markdown, no `html_render` yet):** print a compact chapter map table showing chapter number, title, block count, file count, `+added/-removed`, and the mechanical bucket called out separately. Stop and ask whether to start at Block 1.1, jump to a chapter, or skip mechanical/noise chapters.

## Step 3 - Walk one block at a time

Repeat for the current block only, then **stop and yield** on every turn:

1. Render the block HTML and read its line-numbered diff in one call:
   ```bash
   python3 ~/.agents/skills/pr-walkthrough/pr_walkthrough.py render <cache_dir> --block <id> --show-diff
   ```
2. Call `html_preview` on the returned `html_path`, read `contentHeight`, and call `html_render` with `path: html_path`, `title: "<cursor> - <block title>"`, and `height: clamp(contentHeight, 80, 2000)`.
3. Below the rendered card, write tight Markdown commentary (read `~/.agents/skills/simpler/SKILL.md` and apply its rules as prose style, without invoking `/simpler` as a skill):
   - 2-5 sentences covering what changed, why this approach was chosen, and how it connects to prior blocks. Skip repeating lines already visible above.
   - Clickable file links using absolute paths (`[models.py:120](/abs/path/models.py:120)`) for the key spots so the user can jump straight into T3's file viewer.
   - **Worth checking** (1-2 lines, omit completely when clean) only when you spot a concrete bug, edge case, or risk. Keep it out of the user's ledger unless they confirm (`flag it`).
   - Short resume line ("Say `next` to continue, ask about a line, or flag an issue.").

## Step 4 - Close out and flush the ledger

When the user says `done` / `stop` or advances past the final block:

1. Print a 1-3 sentence recap tying the PR together, plus the consolidated review ledger grouped by severity (`blocker`, `should`, `nit`, `question`) with `path:line` anchors.
2. If the ledger is non-empty, ask which action the user wants (always confirm before writing or posting):
   - Post as a GitHub PR review via `pull_request_review` (confirm verdict `comment` / `request-changes` / `approve` and line comments first, passing `expectedHeadSha` for approvals).
   - Apply the fixes locally on the branch now.
   - Export the ledger via `/to-html`, or leave it in chat.

---

## Reference

### `chapters.json` schema

```json
{
  "title": "PR #412: Add org-scoped permissions",
  "chapters": [
    {
      "id": 1,
      "title": "Schema & models",
      "mechanical": false,
      "blocks": [
        {
          "id": "1.1",
          "title": "Organization seat_cap and Membership role",
          "files": [
            "invoices/models.py",
            {"path": "invoices/admin.py", "hunks": [0, 1]}
          ],
          "collapsed_files": []
        }
      ]
    }
  ]
}
```

### Mid-loop controls

- **Advance:** `next`, `go`, `ok`, `got it`, `fine`, `lgtm` -> move to the next block.
- **Stay and deepen:** any question, `wait`, `go deeper`, `more` -> explain the current block further without advancing (lift the 5-sentence cap for this turn).
- **Tighten:** `shorter` / `too much` -> restate the current block more tersely.
- **Navigate:** `back`, `skip` (block), `skip chapter`, `jump to <chapter|block|file>`, `outline` (reprint chapter map with checkmarks on visited blocks).
- **Inspect a collapsed file:** `expand <file>` -> run `render <cache_dir> --files <file> --show-diff` and show it via `html_preview` + `html_render` without advancing the cursor.
- **Ledger:** `flag <note>`, `blocker: <note>`, `should: <note>`, `nit: <note>`, `comment <file>:<line> <note>`, `flag it` (promotes the current "Worth checking" note), `ledger` (print current items without advancing).
- **Inline fix:** `fix this now` (explicit only) -> apply the requested edit on the local branch, summarize the diff, and stay on the current block until the user advances.
- **Finish:** `stop` / `done` -> go to Step 4.

### Posture

- Keep the repo untouched during the walkthrough unless the user explicitly says `fix this now`.
- Never rewrite or paraphrase diffs inside HTML. Every rendered diff comes verbatim from `pr_walkthrough.py` reading `diff.patch`.
- Never quiz the user; comprehension and pacing belong to them.
