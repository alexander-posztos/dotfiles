#!/usr/bin/env python3
"""Diff indexer, manifest validator, and inline HTML renderer for /pr-walkthrough.

Zero external dependencies (Python 3.10+ stdlib). Keeps verbatim hunks on disk so
large PRs (90+ files) never blow agent context, validates 100% file coverage in
chapters.json, and renders T3 Code theme-aware HTML cards for html_render.
"""

import argparse
import difflib
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HUNK_COLLAPSE_THRESHOLD = 75
HUNK_PREVIEW_LINES = 20
MAX_HTML_BYTES = 450_000  # Stay safely under html_render's 512 KB cap

MECHANICAL_BASENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
    "flake.lock",
}

MECHANICAL_PATTERNS = [
    (re.compile(r"(^|/)dist/"), "generated dist output"),
    (re.compile(r"(^|/)theme/static/css/dist/"), "compiled Tailwind CSS"),
    (re.compile(r"\.min\.(js|css)$"), "minified bundle"),
    (re.compile(r"\.generated\.[^/]+$"), "generated file"),
    (re.compile(r"\.pb\.go$|_pb2\.py$"), "generated protobuf"),
    (re.compile(r"\.snap$"), "test snapshot"),
    (re.compile(r"\.mo$"), "compiled translation catalog"),
    (re.compile(r"\.po$"), "translation catalog"),
    (re.compile(r"(^|/)migrations/\d{4}_[^/]+\.py$"), "Django migration"),
]

# Lightweight regex tokenizers keyed by language group. Order matters: comments
# and strings first so keywords inside them are never highlighted.
LANG_BY_EXT = {
    ".py": "py",
    ".pyi": "py",
    ".js": "js",
    ".mjs": "js",
    ".cjs": "js",
    ".ts": "js",
    ".tsx": "js",
    ".jsx": "js",
    ".html": "html",
    ".htm": "html",
    ".xml": "html",
    ".svg": "html",
    ".css": "css",
    ".scss": "css",
    ".json": "json",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "yaml",
    ".sql": "sql",
    ".sh": "sh",
    ".bash": "sh",
    ".zsh": "sh",
    ".go": "go",
    ".rs": "rust",
    ".rb": "py",
    ".java": "js",
    ".kt": "js",
    ".c": "js",
    ".h": "js",
    ".cpp": "js",
    ".hpp": "js",
    ".md": "md",
}

TOKEN_RULES = {
    "py": re.compile(
        r"(?P<cmt>#[^\n]*)"
        r"|(?P<str>\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<dec>@[A-Za-z_][\w.]*)"
        r"|(?P<kw>\b(?:def|class|return|if|elif|else|for|while|in|not|and|or|is|None|True|False|import|from|as|with|try|except|finally|raise|yield|lambda|pass|break|continue|async|await|assert|del|global|nonlocal|match|case)\b)"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
    ),
    "js": re.compile(
        r"(?P<cmt>//[^\n]*|/\*[\s\S]*?\*/)"
        r"|(?P<str>`(?:\\.|[^`\\])*`|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<kw>\b(?:const|let|var|function|return|if|else|for|while|switch|case|break|continue|default|import|export|from|as|async|await|try|catch|finally|throw|new|class|extends|interface|type|enum|implements|public|private|protected|readonly|null|undefined|true|false|typeof|instanceof|in|of|void|this|super)\b)"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
    ),
    "go": re.compile(
        r"(?P<cmt>//[^\n]*|/\*[\s\S]*?\*/)"
        r"|(?P<str>`[^`]*`|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<kw>\b(?:package|import|func|return|if|else|for|range|switch|case|default|type|struct|interface|map|chan|go|defer|select|break|continue|var|const|nil|true|false|make|len|cap|append|error)\b)"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
    ),
    "rust": re.compile(
        r"(?P<cmt>//[^\n]*|/\*[\s\S]*?\*/)"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\")"
        r"|(?P<kw>\b(?:fn|let|mut|pub|struct|enum|impl|trait|for|in|while|loop|if|else|match|return|use|mod|crate|self|Self|super|where|async|await|move|ref|const|static|type|true|false|Some|None|Ok|Err)\b)"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
    ),
    "html": re.compile(
        r"(?P<cmt><!--[\s\S]*?-->|\{%-?\s*comment\s*-?%\})"
        r"|(?P<dec>\{\{[^}]*\}\}|\{%[^%]*%\})"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<kw></?[A-Za-z][\w:-]*|/?>)"
    ),
    "css": re.compile(
        r"(?P<cmt>/\*[\s\S]*?\*/)"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<dec>@[A-Za-z-]+|--[A-Za-z0-9-]+)"
        r"|(?P<num>\b\d+(?:\.\d+)?(?:px|rem|em|%|vh|vw|ms|s|fr)?\b)"
    ),
    "json": re.compile(
        r"(?P<kw>\"(?:\\.|[^\"\\])*\"(?=\s*:))"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\")"
        r"|(?P<dec>\b(?:true|false|null)\b)"
        r"|(?P<num>-?\b\d+(?:\.\d+)?\b)"
    ),
    "yaml": re.compile(
        r"(?P<cmt>#[^\n]*)"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
        r"|(?P<kw>^[ \t-]*[A-Za-z0-9_.-]+(?=\s*:))"
        r"|(?P<dec>\b(?:true|false|null|yes|no)\b)"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
    ),
    "sql": re.compile(
        r"(?P<cmt>--[^\n]*|/\*[\s\S]*?\*/)"
        r"|(?P<str>'(?:''|[^'])*')"
        r"|(?P<kw>\b(?:SELECT|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|ON|GROUP|BY|ORDER|HAVING|LIMIT|OFFSET|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|ALTER|DROP|TABLE|INDEX|AND|OR|NOT|IN|IS|NULL|AS|DISTINCT|CASE|WHEN|THEN|ELSE|END|UNION|ALL|EXISTS|WITH|RETURNING)\b)",
        re.IGNORECASE,
    ),
    "sh": re.compile(
        r"(?P<cmt>#[^\n]*)"
        r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'[^']*')"
        r"|(?P<dec>\$\{?[A-Za-z_]\w*\}?)"
        r"|(?P<kw>\b(?:if|then|else|elif|fi|for|do|done|while|case|esac|in|function|return|local|export|set|unset|exit|continue|break)\b)"
    ),
    "md": re.compile(
        r"(?P<kw>^#{1,6}\s+.*$)"
        r"|(?P<str>`[^`]+`)"
    ),
}


def run_cmd(cmd, cwd=None, check=True):
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr.strip()}")
    return proc


def unquote_git_path(raw):
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"'):
        inner = raw[1:-1]
        # Decode basic git C-style escapes
        return bytes(inner, "utf-8").decode("unicode_escape")
    return raw


def strip_ab_prefix(path):
    if path.startswith("a/") or path.startswith("b/"):
        return path[2:]
    return path


def detect_mechanical(path, status, added, removed):
    base = os.path.basename(path)
    if base in MECHANICAL_BASENAMES:
        return True, "lockfile"
    if status == "binary":
        return True, "binary file"
    if status == "renamed" and added == 0 and removed == 0:
        return True, "pure rename"
    for pat, reason in MECHANICAL_PATTERNS:
        if pat.search(path):
            return True, reason
    return False, None


HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def parse_unified_diff(patch_text):
    """Parse unified git diff text into structured file and hunk dicts."""
    lines = patch_text.splitlines()
    files = []
    cur = None
    cur_hunk = None
    old_ln = 0
    new_ln = 0

    def finish_hunk():
        nonlocal cur_hunk
        if cur is not None and cur_hunk is not None:
            cur["hunks"].append(cur_hunk)
            cur_hunk = None

    def finish_file():
        nonlocal cur
        finish_hunk()
        if cur is not None:
            mech, reason = detect_mechanical(
                cur["path"], cur["status"], cur["added"], cur["removed"]
            )
            cur["mechanical"] = mech
            cur["mechanical_reason"] = reason
            files.append(cur)
            cur = None

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("diff --git "):
            finish_file()
            rest = line[len("diff --git "):]
            # Parse "a/foo b/bar" handling quoted paths
            m = re.match(r'^(".*?"|\S+)\s+(".*?"|\S+)$', rest)
            if m:
                a_path = strip_ab_prefix(unquote_git_path(m.group(1)))
                b_path = strip_ab_prefix(unquote_git_path(m.group(2)))
            else:
                parts = rest.split(" ")
                mid = len(parts) // 2
                a_path = strip_ab_prefix(" ".join(parts[:mid]))
                b_path = strip_ab_prefix(" ".join(parts[mid:]))
            cur = {
                "path": b_path,
                "old_path": a_path if a_path != b_path else None,
                "status": "modified",
                "added": 0,
                "removed": 0,
                "binary": False,
                "hunks": [],
            }
            i += 1
            continue

        if cur is None:
            # Handle plain unified diffs without "diff --git" prefix
            if line.startswith("--- ") and i + 1 < n and lines[i + 1].startswith("+++ "):
                a_raw = unquote_git_path(line[4:].split("\t")[0])
                b_raw = unquote_git_path(lines[i + 1][4:].split("\t")[0])
                a_path = None if a_raw == "/dev/null" else strip_ab_prefix(a_raw)
                b_path = None if b_raw == "/dev/null" else strip_ab_prefix(b_raw)
                status = "modified"
                if a_path is None:
                    status = "added"
                elif b_path is None:
                    status = "deleted"
                cur = {
                    "path": b_path or a_path or "unknown",
                    "old_path": a_path if (a_path and b_path and a_path != b_path) else None,
                    "status": status,
                    "added": 0,
                    "removed": 0,
                    "binary": False,
                    "hunks": [],
                }
                i += 2
                continue
            i += 1
            continue

        if cur_hunk is None:
            if line.startswith("new file mode"):
                cur["status"] = "added"
            elif line.startswith("deleted file mode"):
                cur["status"] = "deleted"
            elif line.startswith("rename from "):
                cur["old_path"] = unquote_git_path(line[len("rename from "):])
                cur["status"] = "renamed"
            elif line.startswith("rename to "):
                cur["path"] = unquote_git_path(line[len("rename to "):])
                cur["status"] = "renamed"
            elif line.startswith("Binary files ") or line == "GIT binary patch":
                cur["binary"] = True
                cur["status"] = "binary"
            elif line.startswith("--- "):
                a_raw = unquote_git_path(line[4:].split("\t")[0])
                if a_raw == "/dev/null":
                    cur["status"] = "added"
            elif line.startswith("+++ "):
                b_raw = unquote_git_path(line[4:].split("\t")[0])
                if b_raw == "/dev/null":
                    cur["status"] = "deleted"
                else:
                    cur["path"] = strip_ab_prefix(b_raw)
            else:
                hm = HUNK_RE.match(line)
                if hm:
                    old_start = int(hm.group(1))
                    old_count = int(hm.group(2)) if hm.group(2) is not None else 1
                    new_start = int(hm.group(3))
                    new_count = int(hm.group(4)) if hm.group(4) is not None else 1
                    old_ln = old_start
                    new_ln = new_start
                    cur_hunk = {
                        "index": len(cur["hunks"]),
                        "header": line,
                        "context": hm.group(5).strip(),
                        "old_start": old_start,
                        "old_count": old_count,
                        "new_start": new_start,
                        "new_count": new_count,
                        "added": 0,
                        "removed": 0,
                        "lines": [],
                    }
            i += 1
            continue

        # Inside a hunk
        hm = HUNK_RE.match(line)
        if hm:
            finish_hunk()
            old_start = int(hm.group(1))
            old_count = int(hm.group(2)) if hm.group(2) is not None else 1
            new_start = int(hm.group(3))
            new_count = int(hm.group(4)) if hm.group(4) is not None else 1
            old_ln = old_start
            new_ln = new_start
            cur_hunk = {
                "index": len(cur["hunks"]),
                "header": line,
                "context": hm.group(5).strip(),
                "old_start": old_start,
                "old_count": old_count,
                "new_start": new_start,
                "new_count": new_count,
                "added": 0,
                "removed": 0,
                "lines": [],
            }
            i += 1
            continue

        if line.startswith("+"):
            cur_hunk["lines"].append(("+", None, new_ln, line[1:]))
            cur_hunk["added"] += 1
            cur["added"] += 1
            new_ln += 1
        elif line.startswith("-"):
            cur_hunk["lines"].append(("-", old_ln, None, line[1:]))
            cur_hunk["removed"] += 1
            cur["removed"] += 1
            old_ln += 1
        elif line.startswith(" "):
            cur_hunk["lines"].append((" ", old_ln, new_ln, line[1:]))
            old_ln += 1
            new_ln += 1
        elif line.startswith("\\ No newline at end of file"):
            cur_hunk["lines"].append(("\\", None, None, line))
        elif line == "":
            # Empty context line in diffs where trailing space was stripped
            cur_hunk["lines"].append((" ", old_ln, new_ln, ""))
            old_ln += 1
            new_ln += 1
        else:
            # Unexpected header or trailing metadata ends hunk
            finish_hunk()
            continue
        i += 1

    finish_file()
    return files


def build_index(files, cache_dir, source_label, pr_meta=None):
    index_files = []
    for f in files:
        index_files.append({
            "path": f["path"],
            "old_path": f["old_path"],
            "status": f["status"],
            "added": f["added"],
            "removed": f["removed"],
            "mechanical": f["mechanical"],
            "mechanical_reason": f["mechanical_reason"],
            "hunks": [
                {
                    "index": h["index"],
                    "header": h["header"],
                    "old_start": h["old_start"],
                    "old_count": h["old_count"],
                    "new_start": h["new_start"],
                    "new_count": h["new_count"],
                    "added": h["added"],
                    "removed": h["removed"],
                    "total_lines": len(h["lines"]),
                }
                for h in f["hunks"]
            ],
        })
    return {
        "cache_dir": str(cache_dir),
        "source": source_label,
        "pr_meta": pr_meta,
        "total_files": len(files),
        "total_added": sum(f["added"] for f in files),
        "total_removed": sum(f["removed"] for f in files),
        "mechanical_candidates": [f["path"] for f in files if f["mechanical"]],
        "files": index_files,
    }


def slugify(text):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-")
    return slug[:48] or "diff"


def capture_uncommitted(repo):
    parts = []
    tracked = run_cmd(["git", "diff", "HEAD"], cwd=repo, check=False)
    if tracked.returncode != 0:
        # Repo with no commits yet
        tracked = run_cmd(["git", "diff", "--cached"], cwd=repo, check=False)
        wt = run_cmd(["git", "diff"], cwd=repo, check=False)
        parts.append(tracked.stdout)
        parts.append(wt.stdout)
    else:
        parts.append(tracked.stdout)

    untracked = run_cmd(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=repo, check=False
    )
    for rel in untracked.stdout.splitlines():
        rel = rel.strip()
        if not rel:
            continue
        p = run_cmd(
            ["git", "diff", "--no-index", "--", "/dev/null", rel],
            cwd=repo,
            check=False,
        )
        if p.stdout:
            parts.append(p.stdout)
    return "\n".join(x for x in parts if x)


def cmd_prepare(args):
    repo = os.path.abspath(args.repo or os.getcwd())
    pr_meta = None
    source_label = ""
    patch_text = ""

    if args.patch_file:
        if args.patch_file == "-":
            patch_text = sys.stdin.read()
            source_label = args.label or "stdin"
        else:
            patch_text = Path(args.patch_file).read_text(encoding="utf-8", errors="replace")
            source_label = args.label or os.path.basename(args.patch_file)
    elif args.pr:
        source_label = f"pr-{args.pr}"
        patch_text = run_cmd(["gh", "pr", "diff", str(args.pr)], cwd=repo).stdout
        meta_proc = run_cmd(
            [
                "gh", "pr", "view", str(args.pr), "--json",
                "number,title,url,headRefOid,baseRefName,headRefName,body,author",
            ],
            cwd=repo,
            check=False,
        )
        if meta_proc.returncode == 0 and meta_proc.stdout.strip():
            try:
                pr_meta = json.loads(meta_proc.stdout)
            except json.JSONDecodeError:
                pr_meta = None
    elif args.range:
        source_label = f"range-{args.range}"
        patch_text = run_cmd(["git", "diff", args.range], cwd=repo).stdout
    elif args.uncommitted:
        source_label = "uncommitted"
        patch_text = capture_uncommitted(repo)
    else:
        raise SystemExit("Provide one of --pr, --range, --uncommitted, or --patch-file.")

    digest = hashlib.sha1(patch_text.encode("utf-8", errors="replace")).hexdigest()[:8]
    if args.out:
        cache_dir = Path(args.out).resolve()
    else:
        cache_dir = Path("/tmp/pr-walkthrough") / f"{slugify(source_label)}-{digest}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    (cache_dir / "diff.patch").write_text(patch_text, encoding="utf-8")
    files = parse_unified_diff(patch_text)
    index = build_index(files, cache_dir, source_label, pr_meta=pr_meta)
    index["repo"] = repo
    (cache_dir / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")

    summary = {
        "cache_dir": str(cache_dir),
        "index_path": str(cache_dir / "index.json"),
        "patch_path": str(cache_dir / "diff.patch"),
        "repo": repo,
        "source": source_label,
        "total_files": index["total_files"],
        "total_added": index["total_added"],
        "total_removed": index["total_removed"],
        "mechanical_candidates_count": len(index["mechanical_candidates"]),
    }
    if pr_meta:
        summary["pr"] = {
            "number": pr_meta.get("number"),
            "title": pr_meta.get("title"),
            "url": pr_meta.get("url"),
            "headRefOid": pr_meta.get("headRefOid"),
        }
    print(json.dumps(summary, indent=2))


def iter_manifest_file_specs(manifest):
    for ch in manifest.get("chapters", []):
        for blk in ch.get("blocks", []):
            for item in blk.get("files", []):
                yield ch, blk, item, False
            for item in blk.get("collapsed_files", []):
                yield ch, blk, item, True


def normalize_file_spec(item):
    if isinstance(item, str):
        return item, None
    if isinstance(item, dict) and "path" in item:
        return item["path"], item.get("hunks")
    raise ValueError(f"Invalid file spec: {item!r}")


def cmd_validate(args):
    cache_dir = Path(args.cache_dir).resolve()
    index = json.loads((cache_dir / "index.json").read_text(encoding="utf-8"))
    manifest_path = Path(args.manifest).resolve() if args.manifest else (cache_dir / "chapters.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    index_by_path = {f["path"]: f for f in index["files"]}
    seen_files = set()
    covered_hunks = {}  # path -> set of hunk indices, or None when whole file covered
    unknown_files = []
    bad_hunks = []
    seen_block_ids = set()
    duplicate_block_ids = []
    warnings = []

    def record_coverage(path, hunks):
        seen_files.add(path)
        if hunks is None:
            covered_hunks[path] = None
        else:
            if path in covered_hunks and covered_hunks[path] is None:
                return
            covered_hunks.setdefault(path, set()).update(hunks)

    chapters = manifest.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise SystemExit("Manifest must contain a non-empty 'chapters' list.")

    for ch in chapters:
        is_mech = bool(ch.get("mechanical"))
        for blk in ch.get("blocks", []):
            bid = str(blk.get("id", ""))
            if not bid:
                raise SystemExit(f"Block missing 'id' in chapter {ch.get('id')}.")
            if bid in seen_block_ids:
                duplicate_block_ids.append(bid)
            seen_block_ids.add(bid)

            expanded_changed = 0
            for item in blk.get("files", []):
                path, hunks = normalize_file_spec(item)
                if path not in index_by_path:
                    unknown_files.append(path)
                    continue
                record_coverage(path, hunks)
                fmeta = index_by_path[path]
                if hunks is not None:
                    valid_idx = {h["index"] for h in fmeta["hunks"]}
                    for hi in hunks:
                        if hi not in valid_idx:
                            bad_hunks.append(f"{path} hunk {hi}")
                        else:
                            hmeta = fmeta["hunks"][hi]
                            expanded_changed += hmeta["added"] + hmeta["removed"]
                else:
                    expanded_changed += fmeta["added"] + fmeta["removed"]

            for item in blk.get("collapsed_files", []):
                path, hunks = normalize_file_spec(item)
                if path not in index_by_path:
                    unknown_files.append(path)
                    continue
                record_coverage(path, hunks)
                if hunks is not None:
                    valid_idx = {h["index"] for h in index_by_path[path]["hunks"]}
                    for hi in hunks:
                        if hi not in valid_idx:
                            bad_hunks.append(f"{path} hunk {hi}")

            if not is_mech and expanded_changed > 220:
                warnings.append(
                    f"Block {bid} ({blk.get('title', '')}) has {expanded_changed} changed lines; consider splitting."
                )

    missing_files = sorted(set(index_by_path.keys()) - seen_files)
    missing_hunks = []
    for path, hset in sorted(covered_hunks.items()):
        if hset is None:
            continue
        all_idx = {h["index"] for h in index_by_path[path]["hunks"]}
        dropped = sorted(all_idx - hset)
        if dropped:
            missing_hunks.append({"path": path, "missing_hunks": dropped})

    ok = not (missing_files or missing_hunks or unknown_files or bad_hunks or duplicate_block_ids)

    report = {
        "ok": ok,
        "total_diff_files": len(index_by_path),
        "covered_files": len(seen_files),
        "total_chapters": len(chapters),
        "total_blocks": len(seen_block_ids),
        "missing_files": missing_files,
        "missing_hunks": missing_hunks,
        "unknown_files": sorted(set(unknown_files)),
        "bad_hunks": bad_hunks,
        "duplicate_block_ids": duplicate_block_ids,
        "warnings": warnings,
    }
    print(json.dumps(report, indent=2))
    if not ok:
        sys.exit(1)


# ---------- Intra-line word diff + syntax highlighting ----------

WORD_TOKEN_RE = re.compile(r"\w+|[^\w\s]+|\s+")


def compute_word_diff_ranges(old_text, new_text):
    """Return (old_ranges, new_ranges) of changed char intervals if lines are genuinely similar."""
    if not old_text or not new_text:
        return [], []
    if len(old_text) > 500 or len(new_text) > 500:
        return [], []
    a_toks = WORD_TOKEN_RE.findall(old_text)
    b_toks = WORD_TOKEN_RE.findall(new_text)
    # Score similarity on non-whitespace tokens so shared indentation/spaces don't fake matches.
    a_nw = [t for t in a_toks if not t.isspace()]
    b_nw = [t for t in b_toks if not t.isspace()]
    if not a_nw or not b_nw:
        return [], []
    if difflib.SequenceMatcher(None, a_nw, b_nw, autojunk=False).ratio() < 0.52:
        return [], []

    sm = difflib.SequenceMatcher(None, a_toks, b_toks, autojunk=False)
    a_offsets = []
    pos = 0
    for t in a_toks:
        a_offsets.append((pos, pos + len(t)))
        pos += len(t)
    b_offsets = []
    pos = 0
    for t in b_toks:
        b_offsets.append((pos, pos + len(t)))
        pos += len(t)

    old_ranges = []
    new_ranges = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "delete") and i1 < i2:
            old_ranges.append((a_offsets[i1][0], a_offsets[i2 - 1][1]))
        if tag in ("replace", "insert") and j1 < j2:
            new_ranges.append((b_offsets[j1][0], b_offsets[j2 - 1][1]))
    return old_ranges, new_ranges


def get_lang(path):
    _, ext = os.path.splitext(path.lower())
    return LANG_BY_EXT.get(ext)


def syntax_spans(text, lang):
    rule = TOKEN_RULES.get(lang)
    if not rule or not text or len(text) > 600:
        return []
    spans = []
    for m in rule.finditer(text):
        kind = m.lastgroup
        if kind:
            spans.append((m.start(), m.end(), kind))
    return spans


def render_code_html(text, lang, mark_ranges=None, mark_class=""):
    """Merge syntax token spans and word-diff mark ranges into valid escaped HTML."""
    if not text:
        return "&nbsp;"
    n = len(text)
    syn = syntax_spans(text, lang)
    marks = mark_ranges or []
    if not syn and not marks:
        return html.escape(text)

    points = {0, n}
    for s, e, _ in syn:
        points.add(max(0, min(n, s)))
        points.add(max(0, min(n, e)))
    for s, e in marks:
        points.add(max(0, min(n, s)))
        points.add(max(0, min(n, e)))
    pts = sorted(points)

    out = []
    si = 0
    mi = 0
    for k in range(len(pts) - 1):
        a, b = pts[k], pts[k + 1]
        if a == b:
            continue
        while si < len(syn) and syn[si][1] <= a:
            si += 1
        while mi < len(marks) and marks[mi][1] <= a:
            mi += 1
        s_cls = syn[si][2] if (si < len(syn) and syn[si][0] <= a and syn[si][1] >= b) else None
        in_mark = mi < len(marks) and marks[mi][0] <= a and marks[mi][1] >= b

        chunk = html.escape(text[a:b])
        if s_cls:
            chunk = f'<span class="tok-{s_cls}">{chunk}</span>'
        if in_mark and mark_class:
            chunk = f'<mark class="{mark_class}">{chunk}</mark>'
        out.append(chunk)
    return "".join(out)


def pair_hunk_lines(hunk_lines):
    """Group consecutive -/+ runs so we can compute word diffs and split-view rows.

    Returns a list of items:
      ("ctx", old_ln, new_ln, text)
      ("meta", None, None, text)
      ("change", dels, adds, del_marks, add_marks)
    where dels/adds are lists of (old_ln, new_ln, text) and *_marks are parallel
    lists of char ranges.
    """
    groups = []
    i = 0
    n = len(hunk_lines)
    while i < n:
        kind, oln, nln, text = hunk_lines[i]
        if kind == " ":
            groups.append(("ctx", oln, nln, text))
            i += 1
        elif kind == "\\":
            groups.append(("meta", None, None, text))
            i += 1
        elif kind in ("-", "+"):
            dels = []
            adds = []
            while i < n and hunk_lines[i][0] == "-":
                _, o, _, t = hunk_lines[i]
                dels.append((o, None, t))
                i += 1
            while i < n and hunk_lines[i][0] == "+":
                _, _, nl, t = hunk_lines[i]
                adds.append((None, nl, t))
                i += 1
            del_marks = [[] for _ in dels]
            add_marks = [[] for _ in adds]
            if dels and adds and max(len(dels), len(adds)) <= 12:
                pair_count = min(len(dels), len(adds))
                for idx in range(pair_count):
                    om, nm = compute_word_diff_ranges(dels[idx][2], adds[idx][2])
                    del_marks[idx] = om
                    add_marks[idx] = nm
            groups.append(("change", dels, adds, del_marks, add_marks))
        else:
            i += 1
    return groups


def render_hunk_html(file_path, hunk, lang):
    groups = pair_hunk_lines(hunk["lines"])
    header_html = html.escape(hunk["header"])

    unified_rows = []

    def ln_cell(num):
        if num is None:
            return '<td class="ln empty"></td>'
        return f'<td class="ln" data-ln="{num}">{num}</td>'

    for g in groups:
        if g[0] == "ctx":
            _, oln, nln, text = g
            code = render_code_html(text, lang)
            unified_rows.append(
                f'<tr class="row-ctx">{ln_cell(oln)}{ln_cell(nln)}'
                f'<td class="sg">&nbsp;</td><td class="cd">{code}</td></tr>'
            )
        elif g[0] == "meta":
            _, _, _, text = g
            esc = html.escape(text)
            unified_rows.append(
                f'<tr class="row-meta"><td class="ln empty"></td><td class="ln empty"></td>'
                f'<td class="sg"></td><td class="cd">{esc}</td></tr>'
            )
        elif g[0] == "change":
            _, dels, adds, del_marks, add_marks = g
            for idx, (oln, _, text) in enumerate(dels):
                code = render_code_html(text, lang, del_marks[idx], "wd-del")
                unified_rows.append(
                    f'<tr class="row-del">{ln_cell(oln)}{ln_cell(None)}'
                    f'<td class="sg">-</td><td class="cd">{code}</td></tr>'
                )
            for idx, (_, nln, text) in enumerate(adds):
                code = render_code_html(text, lang, add_marks[idx], "wd-add")
                unified_rows.append(
                    f'<tr class="row-add">{ln_cell(None)}{ln_cell(nln)}'
                    f'<td class="sg">+</td><td class="cd">{code}</td></tr>'
                )

    if len(unified_rows) > HUNK_COLLAPSE_THRESHOLD:
        head_rows = "".join(unified_rows[:HUNK_PREVIEW_LINES])
        tail_rows = "".join(unified_rows[HUNK_PREVIEW_LINES:])
        hidden_count = len(unified_rows) - HUNK_PREVIEW_LINES
        table_html = (
            f'<table class="diff-tbl tbl-u"><tbody>{head_rows}</tbody>'
            f'<tbody class="hunk-more" hidden>{tail_rows}</tbody>'
            f'<tbody><tr class="hunk-expand-row"><td colspan="4">'
            f'<button type="button" class="hunk-expand-btn" data-count="{hidden_count}">'
            f"Show remaining {hidden_count} lines</button></td></tr></tbody></table>"
        )
    else:
        table_html = f'<table class="diff-tbl tbl-u"><tbody>{"".join(unified_rows)}</tbody></table>'

    return (
        f'<div class="hunk">'
        f'<div class="hunk-hdr">{header_html}</div>'
        f'<div class="diff-scroll view-u">{table_html}</div>'
        f'<div class="diff-scroll view-s"></div>'
        f"</div>"
    )


STATUS_BADGE = {
    "added": ("A", "st-add"),
    "deleted": ("D", "st-del"),
    "modified": ("M", "st-mod"),
    "renamed": ("R", "st-ren"),
    "binary": ("BIN", "st-bin"),
}


def render_file_card(fobj, hunk_indices=None, collapsed=False, summary_only=False):
    badge_txt, badge_cls = STATUS_BADGE.get(fobj["status"], ("M", "st-mod"))
    path_display = html.escape(fobj["path"])
    if fobj["old_path"] and fobj["old_path"] != fobj["path"]:
        path_display = f'{html.escape(fobj["old_path"])} &rarr; {path_display}'

    hunks = fobj["hunks"]
    if hunk_indices is not None:
        wanted = set(hunk_indices)
        hunks = [h for h in hunks if h["index"] in wanted]
        added = sum(h["added"] for h in hunks)
        removed = sum(h["removed"] for h in hunks)
        slice_note = f' <span class="slice-tag">hunks {",".join(str(i) for i in hunk_indices)}</span>'
    else:
        added = fobj["added"]
        removed = fobj["removed"]
        slice_note = ""

    stats_html = ""
    if added:
        stats_html += f'<span class="stat-add">+{added}</span>'
    if removed:
        stats_html += f'<span class="stat-del">-{removed}</span>'
    if not stats_html:
        stats_html = '<span class="stat-zero">0</span>'

    if summary_only:
        return (
            f'<div class="file-card summary-only">'
            f'<div class="file-hdr static">'
            f'<span class="st {badge_cls}">{badge_txt}</span>'
            f'<span class="fpath">{path_display}{slice_note}</span>'
            f'<span class="fstats">{stats_html}</span>'
            f'<span class="hint-tag">ask to expand</span>'
            f"</div></div>"
        )

    lang = get_lang(fobj["path"])
    if fobj["binary"]:
        body_html = '<div class="empty-msg">Binary file changed.</div>'
    elif not hunks:
        if fobj["status"] == "renamed":
            body_html = '<div class="empty-msg">File renamed with no content changes.</div>'
        elif fobj["status"] == "added":
            body_html = '<div class="empty-msg">Empty file added.</div>'
        elif fobj["status"] == "deleted":
            body_html = '<div class="empty-msg">Empty file deleted.</div>'
        else:
            body_html = '<div class="empty-msg">No hunks in selection.</div>'
    else:
        body_html = "".join(render_hunk_html(fobj["path"], h, lang) for h in hunks)

    open_attr = "" if collapsed else " open"
    esc_path_attr = html.escape(fobj["path"], quote=True)
    return (
        f'<details class="file-card" data-path="{esc_path_attr}"{open_attr}>'
        f'<summary class="file-hdr">'
        f'<span class="chev" aria-hidden="true"></span>'
        f'<span class="st {badge_cls}">{badge_txt}</span>'
        f'<span class="fpath">{path_display}{slice_note}</span>'
        f'<span class="fstats">{stats_html}</span>'
        f"</summary>"
        f'<div class="file-body">{body_html}</div>'
        f"</details>"
    )


CSS = """
*{box-sizing:border-box}
body{margin:0;font:13px/1.45 var(--font-sans,system-ui,-apple-system,sans-serif);color:var(--foreground)}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:0 0 10px}
.tb-left{display:flex;align-items:center;gap:8px;min-width:0;flex:1}
.cursor-pill{font:600 11px/1 var(--font-mono,ui-monospace,monospace);padding:4px 7px;border-radius:var(--radius,6px);background:var(--secondary);color:var(--secondary-foreground,var(--foreground));border:1px solid var(--border);white-space:nowrap}
.btitle{font-size:14px;font-weight:600;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tb-stats{display:flex;align-items:center;gap:6px;font:500 11.5px/1 var(--font-mono,ui-monospace,monospace);white-space:nowrap}
.tb-right{display:flex;align-items:center;gap:6px;flex-shrink:0}
.seg{display:inline-flex;border:1px solid var(--border);border-radius:var(--radius,6px);overflow:hidden;background:var(--card)}
.seg button,.act-btn{appearance:none;border:0;background:transparent;color:var(--muted-foreground);font:500 11.5px/1 var(--font-sans,system-ui,sans-serif);padding:5px 9px;cursor:pointer}
.seg button.active{background:var(--secondary);color:var(--foreground)}
.act-btn{border:1px solid var(--border);border-radius:var(--radius,6px);background:var(--card)}
.act-btn:hover,.seg button:hover{color:var(--foreground)}
.toast{font:500 11px/1 var(--font-mono,ui-monospace,monospace);color:var(--success);opacity:0;transition:opacity .15s;white-space:nowrap}
.toast.show{opacity:1}
.files{display:flex;flex-direction:column;gap:8px}
.file-card{background:var(--card);border:1px solid var(--border);border-radius:var(--radius,8px);overflow:hidden}
.file-hdr{display:flex;align-items:center;gap:7px;padding:7px 10px;cursor:pointer;list-style:none;user-select:none;background:color-mix(in srgb,var(--muted) 55%,var(--card))}
.file-hdr::-webkit-details-marker{display:none}
.file-hdr.static{cursor:default}
.chev{width:0;height:0;border-left:5px solid var(--muted-foreground);border-top:4px solid transparent;border-bottom:4px solid transparent;transition:transform .12s;flex-shrink:0}
details[open]>.file-hdr .chev{transform:rotate(90deg)}
.st{font:600 10px/1 var(--font-mono,ui-monospace,monospace);padding:2px 5px;border-radius:4px;flex-shrink:0}
.st-add{color:var(--success);background:color-mix(in srgb,var(--success) 16%,transparent)}
.st-del{color:var(--destructive);background:color-mix(in srgb,var(--destructive) 16%,transparent)}
.st-mod{color:var(--info,var(--primary));background:color-mix(in srgb,var(--info,var(--primary)) 15%,transparent)}
.st-ren{color:var(--warning);background:color-mix(in srgb,var(--warning) 18%,transparent)}
.st-bin{color:var(--muted-foreground);background:var(--muted)}
.fpath{font:500 12px/1.3 var(--font-mono,ui-monospace,monospace);color:var(--foreground);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.slice-tag,.hint-tag{font:500 10.5px/1 var(--font-sans,system-ui,sans-serif);color:var(--muted-foreground);padding:2px 6px;border-radius:4px;background:var(--muted);margin-left:4px}
.fstats{display:flex;gap:5px;font:600 11px/1 var(--font-mono,ui-monospace,monospace);flex-shrink:0}
.stat-add{color:var(--success)}
.stat-del{color:var(--destructive)}
.stat-zero{color:var(--muted-foreground)}
.file-body{border-top:1px solid var(--border);background:var(--code-background,var(--card))}
.empty-msg{padding:10px 12px;font-size:12px;color:var(--muted-foreground)}
.hunk+.hunk{border-top:1px solid var(--border)}
.hunk-hdr{padding:4px 10px;font:500 11px/1.4 var(--font-mono,ui-monospace,monospace);color:var(--muted-foreground);background:color-mix(in srgb,var(--muted) 70%,transparent);border-bottom:1px solid color-mix(in srgb,var(--border) 65%,transparent);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.diff-scroll{overflow-x:auto}
.view-s{display:none}
.mode-split .view-u{display:none}
.mode-split .view-s{display:block}
.diff-tbl{width:100%;border-collapse:collapse;font:11.5px/1.42 var(--font-mono,ui-monospace,monospace);tab-size:4}
.diff-tbl td{padding:0 6px;vertical-align:top;white-space:pre}
.diff-tbl td.ln{width:1%;min-width:34px;text-align:right;color:var(--muted-foreground);opacity:.72;user-select:none;cursor:pointer;border-right:1px solid color-mix(in srgb,var(--border) 50%,transparent);padding:0 6px}
.diff-tbl td.ln.empty,.diff-tbl td.ln.pad{cursor:default}
.diff-tbl td.ln:not(.empty):not(.pad):hover{opacity:1;color:var(--primary);text-decoration:underline}
.diff-tbl td.sg{width:16px;min-width:16px;text-align:center;user-select:none;padding:0 2px;color:var(--muted-foreground)}
.diff-tbl td.cd{padding:0 8px}
.tbl-s{table-layout:fixed}
.tbl-s td.ln{width:38px}
.tbl-s td.cd{width:calc(50% - 38px);overflow-x:auto;white-space:pre-wrap;overflow-wrap:anywhere}
.tbl-s td.cd.del,.tbl-s td.ln.del{background:color-mix(in srgb,var(--destructive) 12%,transparent)}
.tbl-s td.cd.add,.tbl-s td.ln.add{background:color-mix(in srgb,var(--success) 12%,transparent)}
.tbl-s td.pad{background:color-mix(in srgb,var(--muted) 45%,transparent)}
.row-add td{background:color-mix(in srgb,var(--success) 12%,transparent)}
.row-add td.sg{color:var(--success);font-weight:700}
.row-del td{background:color-mix(in srgb,var(--destructive) 12%,transparent)}
.row-del td.sg{color:var(--destructive);font-weight:700}
.row-meta td{color:var(--muted-foreground);font-style:italic;background:color-mix(in srgb,var(--muted) 35%,transparent)}
mark.wd-add{background:color-mix(in srgb,var(--success) 30%,transparent);color:inherit;border-radius:2px;padding:0 1px}
mark.wd-del{background:color-mix(in srgb,var(--destructive) 30%,transparent);color:inherit;border-radius:2px;padding:0 1px}
.tok-cmt{color:var(--muted-foreground);font-style:italic}
.tok-kw{color:var(--primary);font-weight:600}
.tok-str{color:var(--success)}
.tok-num{color:var(--warning)}
.tok-dec{color:var(--info,var(--accent-foreground,var(--primary)))}
.hunk-expand-row td{padding:5px 10px;text-align:center;background:color-mix(in srgb,var(--muted) 45%,transparent);border-top:1px solid color-mix(in srgb,var(--border) 60%,transparent)}
.hunk-expand-btn{appearance:none;border:1px solid var(--border);background:var(--card);color:var(--foreground);font:500 11px/1 var(--font-sans,system-ui,sans-serif);padding:4px 10px;border-radius:var(--radius,6px);cursor:pointer}
.hunk-expand-btn:hover{border-color:var(--primary);color:var(--primary)}
.sec-label{font:600 11px/1 var(--font-sans,system-ui,sans-serif);text-transform:uppercase;letter-spacing:.05em;color:var(--muted-foreground);margin:12px 0 6px}
@media (max-width:480px){.btitle{font-size:13px}.diff-tbl{font-size:11px}}
"""

JS = """
(function(){
  var root = document.getElementById('wt-root');
  var toast = document.getElementById('wt-toast');
  var toastTimer = null;
  var splitBuilt = false;
  function flash(msg){
    if(!toast) return;
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function(){ toast.classList.remove('show'); }, 1500);
  }
  function copyText(txt){
    if(navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(txt).then(function(){ flash('Copied ' + txt); }, function(){ fallbackCopy(txt); });
    } else { fallbackCopy(txt); }
  }
  function fallbackCopy(txt){
    var ta = document.createElement('textarea');
    ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); flash('Copied ' + txt); } catch(e) {}
    document.body.removeChild(ta);
  }
  function buildSplitViews(){
    if(splitBuilt) return;
    splitBuilt = true;
    document.querySelectorAll('.hunk').forEach(function(hunk){
      var uTbl = hunk.querySelector('.tbl-u');
      var sWrap = hunk.querySelector('.view-s');
      if(!uTbl || !sWrap) return;
      var rows = Array.prototype.slice.call(uTbl.querySelectorAll('tr:not(.hunk-expand-row)'));
      var out = [];
      var i = 0;
      while(i < rows.length){
        var r = rows[i];
        if(r.classList.contains('row-ctx')){
          var c = r.children;
          out.push('<tr class="row-ctx">' + c[0].outerHTML + c[3].outerHTML + c[1].outerHTML + c[3].outerHTML + '</tr>');
          i++;
        } else if(r.classList.contains('row-meta')){
          var cm = r.children;
          out.push('<tr class="row-meta"><td class="ln empty"></td>' + cm[3].outerHTML + '<td class="ln empty"></td><td class="cd"></td></tr>');
          i++;
        } else if(r.classList.contains('row-del') || r.classList.contains('row-add')){
          var dels = [], adds = [];
          while(i < rows.length && rows[i].classList.contains('row-del')){ dels.push(rows[i++]); }
          while(i < rows.length && rows[i].classList.contains('row-add')){ adds.push(rows[i++]); }
          var m = Math.max(dels.length, adds.length);
          for(var k = 0; k < m; k++){
            var left = '<td class="ln pad"></td><td class="cd pad"></td>';
            var right = '<td class="ln pad"></td><td class="cd pad"></td>';
            if(k < dels.length){
              var dc = dels[k].children;
              var dln = dc[0].getAttribute('data-ln');
              left = '<td class="ln del" data-ln="' + dln + '">' + dln + '</td><td class="cd del">' + dc[3].innerHTML + '</td>';
            }
            if(k < adds.length){
              var ac = adds[k].children;
              var aln = ac[1].getAttribute('data-ln');
              right = '<td class="ln add" data-ln="' + aln + '">' + aln + '</td><td class="cd add">' + ac[3].innerHTML + '</td>';
            }
            out.push('<tr>' + left + right + '</tr>');
          }
        } else { i++; }
      }
      var preview = 20;
      if(out.length > 75){
        var hidden = out.length - preview;
        sWrap.innerHTML = '<table class="diff-tbl tbl-s"><tbody>' + out.slice(0, preview).join('') + '</tbody>'
          + '<tbody class="hunk-more" hidden>' + out.slice(preview).join('') + '</tbody>'
          + '<tbody><tr class="hunk-expand-row"><td colspan="4"><button type="button" class="hunk-expand-btn" data-count="' + hidden + '">Show remaining ' + hidden + ' lines</button></td></tr></tbody></table>';
      } else {
        sWrap.innerHTML = '<table class="diff-tbl tbl-s"><tbody>' + out.join('') + '</tbody></table>';
      }
    });
  }
  document.addEventListener('click', function(ev){
    var ln = ev.target.closest('td.ln[data-ln]');
    if(ln){
      var card = ln.closest('.file-card');
      var path = card ? card.getAttribute('data-path') : '';
      copyText((path ? path + ':' : '') + ln.getAttribute('data-ln'));
      return;
    }
    var btn = ev.target.closest('.hunk-expand-btn');
    if(btn){
      var tbl = btn.closest('table');
      var more = tbl && tbl.querySelector('tbody.hunk-more');
      if(more){
        var showing = !more.hidden;
        more.hidden = showing;
        btn.textContent = showing ? ('Show remaining ' + btn.getAttribute('data-count') + ' lines') : 'Collapse lines';
      }
      return;
    }
    var modeBtn = ev.target.closest('button[data-mode]');
    if(modeBtn){
      var mode = modeBtn.getAttribute('data-mode');
      if(mode === 'split') buildSplitViews();
      root.classList.toggle('mode-split', mode === 'split');
      document.querySelectorAll('button[data-mode]').forEach(function(b){
        b.classList.toggle('active', b === modeBtn);
      });
      return;
    }
    if(ev.target.id === 'btn-toggle-all'){
      var cards = Array.prototype.slice.call(document.querySelectorAll('details.file-card'));
      var anyOpen = cards.some(function(d){ return d.open; });
      cards.forEach(function(d){ d.open = !anyOpen; });
      ev.target.textContent = anyOpen ? 'Expand all' : 'Collapse all';
    }
  });
})();
"""


def build_html_document(cursor_label, title, expanded_specs, collapsed_specs, files_by_path):
    total_added = 0
    total_removed = 0
    expanded_cards = []
    for path, hunks in expanded_specs:
        fobj = files_by_path[path]
        if hunks is not None:
            wanted = set(hunks)
            total_added += sum(h["added"] for h in fobj["hunks"] if h["index"] in wanted)
            total_removed += sum(h["removed"] for h in fobj["hunks"] if h["index"] in wanted)
        else:
            total_added += fobj["added"]
            total_removed += fobj["removed"]
        expanded_cards.append(render_file_card(fobj, hunk_indices=hunks, collapsed=False))

    # Budget remaining HTML bytes for collapsed files so we stay safely under 512 KB.
    used_bytes = len(CSS) + len(JS) + sum(len(c.encode("utf-8")) for c in expanded_cards) + 4096
    collapsed_cards = []
    for path, hunks in collapsed_specs:
        fobj = files_by_path[path]
        if hunks is not None:
            wanted = set(hunks)
            total_added += sum(h["added"] for h in fobj["hunks"] if h["index"] in wanted)
            total_removed += sum(h["removed"] for h in fobj["hunks"] if h["index"] in wanted)
        else:
            total_added += fobj["added"]
            total_removed += fobj["removed"]
        card = render_file_card(fobj, hunk_indices=hunks, collapsed=True)
        card_bytes = len(card.encode("utf-8"))
        if used_bytes + card_bytes <= MAX_HTML_BYTES:
            collapsed_cards.append(card)
            used_bytes += card_bytes
        else:
            collapsed_cards.append(render_file_card(fobj, hunk_indices=hunks, summary_only=True))

    collapsed_section = ""
    if collapsed_cards:
        label = (
            f"Also in this block ({len(collapsed_cards)} collapsed)"
            if expanded_cards
            else f"{len(collapsed_cards)} files (click to expand)"
        )
        collapsed_section = (
            f'<div class="sec-label">{html.escape(label)}</div>'
            f'<div class="files">{"".join(collapsed_cards)}</div>'
        )

    toggle_label = "Collapse all" if expanded_cards else "Expand all"
    cursor_html = (
        f'<span class="cursor-pill">{html.escape(cursor_label)}</span>'
        if cursor_label
        else ""
    )

    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>"
        '<div id="wt-root">'
        '<div class="topbar">'
        f'<div class="tb-left">{cursor_html}'
        f'<h1 class="btitle">{html.escape(title)}</h1>'
        f'<span class="tb-stats"><span class="stat-add">+{total_added}</span>'
        f'<span class="stat-del">-{total_removed}</span></span>'
        '<span id="wt-toast" class="toast"></span>'
        "</div>"
        '<div class="tb-right">'
        '<div class="seg" role="group" aria-label="Diff layout">'
        '<button type="button" data-mode="unified" class="active">Unified</button>'
        '<button type="button" data-mode="split">Split</button>'
        "</div>"
        f'<button type="button" id="btn-toggle-all" class="act-btn">{toggle_label}</button>'
        "</div></div>"
        f'<div class="files">{"".join(expanded_cards)}</div>'
        f"{collapsed_section}"
        "</div>"
        f"<script>{JS}</script></body></html>"
    ), total_added, total_removed


def format_plain_diff(specs, files_by_path):
    """Compact line-numbered diff text for the agent to read without loading the full patch."""
    out = []
    for path, hunks in specs:
        fobj = files_by_path[path]
        out.append(f"=== {path} ({fobj['status']}, +{fobj['added']}/-{fobj['removed']}) ===")
        if fobj["binary"]:
            out.append("  [binary file]")
            continue
        selected = fobj["hunks"]
        if hunks is not None:
            wanted = set(hunks)
            selected = [h for h in selected if h["index"] in wanted]
        for h in selected:
            out.append(h["header"])
            for kind, oln, nln, text in h["lines"]:
                if kind == "+":
                    out.append(f"     {nln:>5} + {text}")
                elif kind == "-":
                    out.append(f"{oln:>5}      - {text}")
                elif kind == " ":
                    out.append(f"{oln:>5} {nln:>5}   {text}")
                else:
                    out.append(f"           {text}")
    return "\n".join(out)


def find_block(manifest, block_id):
    for ch in manifest.get("chapters", []):
        blocks = ch.get("blocks", [])
        for idx, blk in enumerate(blocks):
            if str(blk.get("id")) == str(block_id):
                return ch, blk, idx + 1, len(blocks)
    raise SystemExit(f"Block '{block_id}' not found in chapters.json.")


def cmd_render(args):
    cache_dir = Path(args.cache_dir).resolve()
    patch_text = (cache_dir / "diff.patch").read_text(encoding="utf-8", errors="replace")
    files = parse_unified_diff(patch_text)
    files_by_path = {f["path"]: f for f in files}

    expanded_specs = []
    collapsed_specs = []
    cursor_label = ""
    title = ""
    out_name = ""

    if args.block:
        manifest_path = Path(args.manifest).resolve() if args.manifest else (cache_dir / "chapters.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        ch, blk, pos, total_in_ch = find_block(manifest, args.block)
        ch_id = ch.get("id", "")
        cursor_label = f"Block {blk['id']} · Ch {ch_id} ({pos}/{total_in_ch})"
        title = blk.get("title") or ch.get("title") or f"Block {blk['id']}"
        for item in blk.get("files", []):
            expanded_specs.append(normalize_file_spec(item))
        for item in blk.get("collapsed_files", []):
            collapsed_specs.append(normalize_file_spec(item))
        out_name = f"block-{slugify(str(blk['id']))}.html"
    elif args.files:
        cursor_label = args.cursor or "Inspect"
        title = args.title or ", ".join(os.path.basename(p) for p in args.files[:3])
        for p in args.files:
            expanded_specs.append((p, None))
        out_name = f"files-{slugify(title)}.html"
    else:
        raise SystemExit("Provide either --block <id> or --files <path...>.")

    for p, _ in expanded_specs + collapsed_specs:
        if p not in files_by_path:
            raise SystemExit(f"File not in diff.patch: {p}")

    doc, added, removed = build_html_document(
        cursor_label, title, expanded_specs, collapsed_specs, files_by_path
    )
    out_path = Path(args.out).resolve() if args.out else (cache_dir / out_name)
    out_path.write_text(doc, encoding="utf-8")

    meta = {
        "html_path": str(out_path),
        "title": title,
        "cursor": cursor_label,
        "expanded_files": [p for p, _ in expanded_specs],
        "collapsed_files": [p for p, _ in collapsed_specs],
        "added": added,
        "removed": removed,
        "html_bytes": len(doc.encode("utf-8")),
    }
    print(json.dumps(meta, indent=2))
    if args.show_diff:
        print("\n--- BLOCK DIFF ---")
        print(format_plain_diff(expanded_specs, files_by_path))


def main():
    parser = argparse.ArgumentParser(description="Helper for /pr-walkthrough.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="Capture and index a unified diff.")
    src = p_prep.add_mutually_exclusive_group(required=True)
    src.add_argument("--pr", help="GitHub PR number or URL (uses gh CLI).")
    src.add_argument("--range", help="Git diff range (e.g. origin/main...HEAD).")
    src.add_argument("--uncommitted", action="store_true", help="Working tree + untracked diff.")
    src.add_argument("--patch-file", help="Path to unified diff file, or '-' for stdin.")
    p_prep.add_argument("--repo", help="Repo path (defaults to cwd).")
    p_prep.add_argument("--label", help="Short label for cache directory name.")
    p_prep.add_argument("--out", help="Explicit cache directory path.")
    p_prep.set_defaults(func=cmd_prepare)

    p_val = sub.add_parser("validate", help="Validate chapters.json coverage against index.json.")
    p_val.add_argument("cache_dir", help="Cache directory created by prepare.")
    p_val.add_argument("--manifest", help="Path to chapters.json (default: <cache_dir>/chapters.json).")
    p_val.set_defaults(func=cmd_validate)

    p_ren = sub.add_parser("render", help="Render a block or file list to T3 inline HTML.")
    p_ren.add_argument("cache_dir", help="Cache directory created by prepare.")
    p_ren.add_argument("--block", help="Block ID from chapters.json (e.g. 1.1).")
    p_ren.add_argument("--files", nargs="+", help="Ad-hoc file paths from the diff.")
    p_ren.add_argument("--title", help="Custom card title (with --files).")
    p_ren.add_argument("--cursor", help="Custom cursor pill (with --files).")
    p_ren.add_argument("--manifest", help="Path to chapters.json.")
    p_ren.add_argument("--out", help="Output HTML file path.")
    p_ren.add_argument(
        "--show-diff",
        action="store_true",
        help="Also print line-numbered diff text of expanded files to stdout.",
    )
    p_ren.set_defaults(func=cmd_render)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
