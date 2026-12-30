"""Close GitHub promises as kept from what happened on GitHub, not from words.

A promise I made on issue or PR X (OWNER/REPO#N) is kept when:
  a. I opened a PR after the promise that references X ("fixes #N", "closes #N", or a link to X), and it was merged; or
  b. X is an issue that I closed myself, after the promise, as "completed".
If anything is unclear, the promise stays open. Someone else closing the issue never counts.
Each promise is checked at most once every 6 hours; the last check time is stored on it as "gh_checked".
"""
import datetime as dt
import re

from . import gateway

EVERY = dt.timedelta(hours=6)
LINK = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/(?:issues|pull)/(\d+)(?:[/?#].*)?$")
SUBJECT = re.compile(r"^([\w.-]+)/([\w.-]+)#(\d+)\b")
KEYWORD = r"(?:fix|fixes|fixed|close|closes|closed|resolve|resolves|resolved)"


def target(p):
    """(owner, repo, number) of the issue/PR the promise was made on, or None if the link and subject disagree."""
    m = LINK.match(p.get("link") or "")
    s = SUBJECT.match(p.get("subject") or "")
    if not m:
        return None
    t = (m.group(1), m.group(2), int(m.group(3)))
    if s and (s.group(1).lower(), s.group(2).lower(), int(s.group(3))) != (t[0].lower(), t[1].lower(), t[2]):
        return None
    return t


def references(pr, owner, repo, num):
    """Does this PR's title or body say it fixes/closes X, or link to X?"""
    text = f"{pr.get('title') or ''}\n{pr.get('body') or ''}"
    full = re.escape(f"{owner}/{repo}")
    same_repo = (pr.get("repository_url") or "").lower().endswith(f"/repos/{owner}/{repo}".lower())
    pats = [rf"\b{KEYWORD}:?\s+{full}#{num}\b",
            rf"https://github\.com/{full}/(?:issues|pull)/{num}\b"]
    if same_repo:
        pats.append(rf"\b{KEYWORD}:?\s+#{num}\b")
    return any(re.search(x, text, re.I) for x in pats)


def _login(u):
    return ((u or {}).get("login") or "").lower()


def _merged_at(pr):
    """The merge date of a PR (issue-shaped dict), asking GitHub when the dict doesn't say."""
    info = pr.get("pull_request") or {}
    if "merged_at" in info:
        return (info.get("merged_at") or "")[:10] or None
    m = re.search(r"/repos/([\w.-]+/[\w.-]+)$", pr.get("repository_url") or "")
    if not m or not pr.get("number"):
        return None
    full = gateway.request("github", "GET", f"/repos/{m.group(1)}/pulls/{pr['number']}")
    return (full.get("merged_at") or "")[:10] if full.get("merged") else None


def _kept_by_pr(prs, p, me, owner, repo, num):
    for pr in prs:
        if not isinstance(pr, dict) or "pull_request" not in pr or _login(pr.get("user")) != me:
            continue
        if (pr.get("created_at") or "")[:10] < p["sent"] or not references(pr, owner, repo, num):
            continue
        merged = _merged_at(pr)
        if merged and merged >= p["sent"]:
            return merged, {"why": f"PR #{pr.get('number')} merged", "link": pr.get("html_url", "")}
    return None


def check_one(p, me):
    """Returns (date, kept_by) if GitHub shows the promise kept, else None."""
    t = target(p)
    if not t:
        return None
    owner, repo, num = t
    base = f"/repos/{owner}/{repo}/issues/{num}"
    # a. a merged PR of mine that references X
    timeline = gateway.request("github", "GET", f"{base}/timeline", query={"per_page": 100})
    if isinstance(timeline, list):
        prs = [((e.get("source") or {}).get("issue") or {}) for e in timeline
               if isinstance(e, dict) and e.get("event") == "cross-referenced"
               and (e.get("source") or {}).get("type") == "issue"]
    else:
        found = gateway.request("github", "GET", "/search/issues",
                                query={"q": f"repo:{owner}/{repo} is:pr is:merged author:{me} {num}", "per_page": 30})
        prs = found.get("items", []) if isinstance(found, dict) else []
    hit = _kept_by_pr(prs, p, me, owner, repo, num)
    if hit:
        return hit
    # b. X is an issue I closed myself, as completed, after the promise
    issue = gateway.request("github", "GET", base)
    if not isinstance(issue, dict) or "pull_request" in issue:
        return None
    closed = (issue.get("closed_at") or "")[:10]
    if issue.get("state") == "closed" and issue.get("state_reason") == "completed" and closed and \
            closed >= p["sent"] and me and _login(issue.get("closed_by")) == me:
        return closed, {"why": "issue closed as completed", "link": issue.get("html_url") or p["link"].split("#")[0]}
    return None


def check(items, now=None):
    """Check open GitHub promises I made (each at most once every 6 hours). Returns (kept, errors)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    due = []
    for p in items:
        if p.get("status") != "open" or p.get("source") != "github" or p.get("direction") != "mine":
            continue
        try:
            last = dt.datetime.fromisoformat(p["gh_checked"].replace("Z", "+00:00")) if p.get("gh_checked") else None
        except ValueError:
            last = None
        if last is None or now - last >= EVERY:
            due.append(p)
    if not due:
        return [], {}
    me = _login(gateway.request("github", "GET", "/user"))
    if not me:
        return [], {"github_kept": "could not read who I am on GitHub"}
    kept, errors = [], {}
    for p in due:
        try:
            hit = check_one(p, me)
        except Exception as e:
            errors[p["id"]] = str(e)[:200]
            continue  # not stamped: try again next scan
        p["gh_checked"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        if hit:
            p["status"], p["closed"], p["kept_by"] = "kept", hit[0], hit[1]
            p["kept_link"] = hit[1]["link"]
            kept.append(p)
    return kept, errors
