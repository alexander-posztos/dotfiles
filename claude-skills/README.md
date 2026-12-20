# Claude Code skills

A few custom [Claude Code](https://claude.com/claude-code) skills I use day to day.

| Skill | What it does |
|-------|--------------|
| `grill-me` | Interviews you relentlessly about a plan or design, walking each branch of the decision tree until you reach shared understanding. Good before you start building. |
| `handoff` | Generates a copy-pasteable prompt to continue the work in a fresh Claude Code session, so you can start clean instead of dragging a bloated context along. |
| `to-html` | Re-renders what the conversation already produced as one self-contained HTML page and opens it in the browser. The page is editable: you correct wording in place and leave comments per block, then hand the result back with one click. |
| `close-the-loop` | A bug-fix loop for web apps: reproduce the bug as a failing test (red), make the smallest fix, confirm it in a real browser with Playwright, watch the test go green, then graduate that test into the suite as a permanent regression guard. |
| `texten-at` | German copy without AI tells, in Austrian standard German. 27 patterns (English-shaped German, AI vocabulary, grammar and structure tells) plus a Germany-German to Austrian mapping. Audits or rewrites. See its own [README](texten-at/README.md). |
| `walkthrough` | Walks any target one plain-language block at a time (uses the `simpler` voice by default, adapts to explain, hands-on guide, or item-by-item decide modes, and renders inline HTML visuals in T3 Code when helpful). |
| `pr-walkthrough` | Block-by-block PR and diff walkthrough inside T3 Code. Maps large PRs into dependency-ordered semantic chapters with a noise bucket, renders verbatim interactive HTML diffs inline via `html_render`, and tracks a review ledger you can post to GitHub or fix locally. |
| `variants` | Builds N genuinely distinct design variants of a UI section inside the real app behind a floating switcher. You flip through them live, pick one, and it promotes the winner and deletes the scaffolding. |
| `strategy-debate` | Multi-round strategy debate across the Arena model roster via T3 Code `delegate_task`, with a synthesis of agreements, disputes, a recommendation and evidence to collect. |
| `simpler` | Re-explains the previous answer in ASD-STE100-inspired simplified language. For when an explanation didn't land. |
| `implement` | GitHub issue in, PR out, with proof: own worktree and dev server per issue, red/green tests, a browser click-through with screenshots, a cross-model review (`cross-review`), a Codex Astra UI click-through, and an HTML report in chat that says where to click. See its own [README](implement/README.md). |
| `cross-review` | Cross-model code review in T3 Code using the Arena model roster. Hands a commit, range or uncommitted changes to parallel reviewers via `delegate_task`, relays their reports verbatim, and regrades each finding (blocker, should, nit) against the code. Ends with an APPROVE / CHANGES verdict. |
| `arena` | Cross-model debate on a non-obvious decision in T3 Code. Five models from four providers answer blind via `delegate_task`, rebut each other once with anonymized answers, and the moderator reports agreements, disputes, new angles and a recommendation. |

## Install

Run `./link.sh` to symlink all skills into `~/.agents/skills/` (shared across
Claude Code, Codex, Grok, and Antigravity), or link an individual skill:

```bash
ln -s "$PWD/grill-me" ~/.agents/skills/grill-me
```

Then invoke it in a session: `/grill-me`, `/handoff`, `/to-html`, `/close-the-loop`,
`/texten-at`, `/walkthrough`, `/pr-walkthrough`, `/variants`, `/strategy-debate`, `/simpler`, `/implement 123`, `/cross-review main..HEAD`, `/arena <decision>` (or just ask in plain language).