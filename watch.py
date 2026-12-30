#!/usr/bin/env python3
"""Pure-stdlib public repository event watcher for GitHub Actions."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

STATE_PATH = Path("state.json")
OWNER_REPO = os.environ.get("GITHUB_REPOSITORY", "svenco31415/competition-radar")
FEED_ISSUE = int(os.environ.get("FEED_ISSUE", "1"))
MENTION = os.environ.get("NOTIFY_MENTION", "svenco31415").lstrip("@")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

WATCHED_REPOS = [
    "model-checking/verify-rust-std",
    "Alpha-Z-Pte-Ltd/frontieror-challenge-starter",
    "Alpha-Z-Pte-Ltd/ACRE",
    "Znbne/telco-retrieve",
    "mixedinteger/MIPcc27",
    "flux-rs/flux",
    "model-checking/kani",
    "verifast/verifast",
    "prototypefund/ptf-site",
]
VRSTD_REPO = "model-checking/verify-rust-std"
VRSTD_PROPOSALS = [757, 768, 770, 772, 774]
VRSTD_TRACKED_PRS = [864, 868, 869, 870, 907]
VRSTD_KNOWN_MAX_ISSUE = 746


def _gh_request(method: str, url: str, body: dict[str, Any] | None = None, allow_404: bool = False) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "competition-radar/1.0",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and allow_404:
            return None
        raise


def _clean_text(val: Any, limit: int = 100) -> str:
    s = str(val or "").replace("\n", " ").replace("\r", " ").replace("`", "'")
    return s[:limit].strip()


def collect_snapshot() -> dict[str, Any]:
    snap: dict[str, Any] = {"repos": {}, "vrstd_proposals": {}, "vrstd_prs": {}, "vrstd_new_challenges": []}
    for slug in WATCHED_REPOS:
        base = f"https://api.github.com/repos/{slug}"
        try:
            meta = _gh_request("GET", base)
            rel = _gh_request("GET", f"{base}/releases/latest", allow_404=True)
            issues = _gh_request("GET", f"{base}/issues?state=open&sort=created&direction=desc&per_page=5")
            non_pr = [it for it in (issues if isinstance(issues, list) else []) if isinstance(it, dict) and "pull_request" not in it]
            max_issue = max((int(it.get("number") or 0) for it in non_pr), default=0)
            snap["repos"][slug] = {
                "pushed_at": meta.get("pushed_at"),
                "release_tag": rel.get("tag_name") if isinstance(rel, dict) else None,
                "max_issue": max_issue,
                "latest_issue_title": _clean_text(non_pr[0].get("title")) if non_pr else "",
                "latest_issue_url": str(non_pr[0].get("html_url") or "") if non_pr else "",
            }
        except Exception as exc:
            print(f"WARN repo {slug}: {type(exc).__name__}: {exc}")

    base_v = f"https://api.github.com/repos/{VRSTD_REPO}"
    for num in VRSTD_PROPOSALS:
        try:
            d = _gh_request("GET", f"{base_v}/pulls/{num}")
            snap["vrstd_proposals"][str(num)] = {
                "state": d.get("state"),
                "merged_at": d.get("merged_at"),
                "title": _clean_text(d.get("title")),
                "url": str(d.get("html_url") or ""),
            }
        except Exception as exc:
            print(f"WARN proposal {num}: {type(exc).__name__}")

    for num in VRSTD_TRACKED_PRS:
        try:
            d = _gh_request("GET", f"{base_v}/pulls/{num}")
            snap["vrstd_prs"][str(num)] = {
                "state": d.get("state"),
                "mergeable": d.get("mergeable"),
                "comments": int(d.get("comments") or 0),
                "review_comments": int(d.get("review_comments") or 0),
                "labels": sorted(str(l.get("name") or "") for l in (d.get("labels") or [])),
                "url": str(d.get("html_url") or ""),
            }
        except Exception as exc:
            print(f"WARN pr {num}: {type(exc).__name__}")

    try:
        ch_issues = _gh_request("GET", f"{base_v}/issues?labels=Challenge&state=open&per_page=30")
        snap["vrstd_new_challenges"] = [
            {"number": int(it.get("number") or 0), "title": _clean_text(it.get("title")), "url": str(it.get("html_url") or "")}
            for it in (ch_issues if isinstance(ch_issues, list) else [])
            if isinstance(it, dict) and "pull_request" not in it and int(it.get("number") or 0) > VRSTD_KNOWN_MAX_ISSUE
        ]
    except Exception as exc:
        print(f"WARN challenges: {type(exc).__name__}")

    return snap


def diff_snapshots(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    events: list[str] = []
    prev_repos = prev.get("repos") or {}
    for slug, c in (cur.get("repos") or {}).items():
        p = prev_repos.get(slug)
        if not isinstance(p, dict):
            continue
        notes: list[str] = []
        if c.get("pushed_at") != p.get("pushed_at"):
            notes.append(f"push `{c.get('pushed_at')}`")
        if c.get("release_tag") and c.get("release_tag") != p.get("release_tag"):
            notes.append(f"release `{c.get('release_tag')}`")
        if int(c.get("max_issue") or 0) > int(p.get("max_issue") or 0):
            notes.append(f"new issue #{c.get('max_issue')} (`{c.get('latest_issue_title')}`)")
        if notes:
            events.append(f"- **{slug}**: " + ", ".join(notes))

    prev_props = prev.get("vrstd_proposals") or {}
    for num, c in (cur.get("vrstd_proposals") or {}).items():
        p = prev_props.get(num) or {}
        if c.get("merged_at") and not p.get("merged_at"):
            events.append(f"- **PROPOSAL MERGED `{VRSTD_REPO}#{num}`**: {c.get('title')} ({c.get('url')})")
        elif p and c.get("state") != p.get("state"):
            events.append(f"- **Proposal state `{VRSTD_REPO}#{num}`**: `{p.get('state')}` -> `{c.get('state')}`")

    prev_prs = prev.get("vrstd_prs") or {}
    for num, c in (cur.get("vrstd_prs") or {}).items():
        p = prev_prs.get(num)
        if not isinstance(p, dict):
            continue
        p_sig = (p.get("state"), p.get("mergeable"), p.get("comments"), p.get("review_comments"), p.get("labels"))
        c_sig = (c.get("state"), c.get("mergeable"), c.get("comments"), c.get("review_comments"), c.get("labels"))
        if p_sig != c_sig:
            events.append(
                f"- **PR update `{VRSTD_REPO}#{num}`**: state=`{c.get('state')}` mergeable=`{c.get('mergeable')}` "
                f"comments=`{c.get('comments')}/{c.get('review_comments')}` labels=`{c.get('labels')}`"
            )

    prev_ch = {int(x.get("number") or 0) for x in (prev.get("vrstd_new_challenges") or []) if isinstance(x, dict)}
    for it in (cur.get("vrstd_new_challenges") or []):
        num = int(it.get("number") or 0)
        if num and num not in prev_ch:
            events.append(f"- **NEW CHALLENGE `{VRSTD_REPO}#{num}`**: {it.get('title')} ({it.get('url')})")
    return events


def main() -> int:
    is_baseline = not STATE_PATH.is_file()
    prev = json.loads(STATE_PATH.read_text(encoding="utf-8")) if not is_baseline else {}
    cur = collect_snapshot()

    if is_baseline:
        STATE_PATH.write_text(json.dumps(cur, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("Baseline state.json created.")
        return 0

    events = diff_snapshots(prev, cur)
    if events:
        if TOKEN and FEED_ISSUE > 0:
            body = (
                f"@{MENTION} **Upstream repository changes detected:**\n\n"
                + "\n".join(events[:25])
                + "\n\n_Note: Upstream titles/labels are untrusted external metadata._"
            )
            _gh_request("POST", f"https://api.github.com/repos/{OWNER_REPO}/issues/{FEED_ISSUE}/comments", {"body": body})
            print(f"Posted {len(events)} events to issue #{FEED_ISSUE}.")
        else:
            print("Events detected (no token/issue):", events)
    else:
        print("No changes detected.")

    # Preserve monotonic max_issue watermark per repo
    merged_repos = dict(prev.get("repos") or {})
    for slug, c in (cur.get("repos") or {}).items():
        p = merged_repos.get(slug) if isinstance(merged_repos.get(slug), dict) else {}
        merged_repos[slug] = {**c, "max_issue": max(int(p.get("max_issue") or 0), int(c.get("max_issue") or 0))}
    cur["repos"] = merged_repos
    STATE_PATH.write_text(json.dumps(cur, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
