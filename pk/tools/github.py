"""GitHub, as the owner: read issues and pull requests; comment, open and close issues after an OK."""
import re

from . import tool
from .. import gateway

COMMENTS = 30


def _repo(repo):
    repo = repo.strip()
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo) or any(set(x) == {"."} for x in repo.split("/")):
        raise ValueError(f"repo must look like owner/name, not {repo[:80]!r}")
    return repo


def _num(number):
    n = number.strip().lstrip("#")
    if not re.match(r"^[0-9]{1,9}$", n):
        raise ValueError(f"number must be an issue or PR number, not {number[:40]!r}")
    return n


def _who(d):
    return (d.get("user") or {}).get("login", "")


@tool("github", "read", "Read a GitHub issue or pull request with its latest comments.",
      {"repo": "owner/name", "number": "The issue or PR number"})
def github_read(repo, number):
    base = f"/repos/{_repo(repo)}/issues/{_num(number)}"
    i = gateway.request("github", "GET", base)
    total = i.get("comments") or 0
    page = max(1, -(-total // 100))  # comments come oldest first: the last page has the latest
    comments = gateway.request("github", "GET", f"{base}/comments", query={"per_page": 100, "page": page}) or []
    if page > 1 and len(comments) < COMMENTS:
        comments = (gateway.request("github", "GET", f"{base}/comments",
                                    query={"per_page": 100, "page": page - 1}) or []) + comments
    return {"title": i.get("title"), "is_pull_request": "pull_request" in i, "state": i.get("state"), "author": _who(i),
            "assignees": [a.get("login") for a in i.get("assignees") or []],
            "labels": [x.get("name") for x in i.get("labels") or [] if isinstance(x, dict)],
            "body": (i.get("body") or "")[:4000], "link": i.get("html_url"), "comments_in_total": total,
            "comments": [{"author": _who(c), "date": (c.get("created_at") or "")[:10], "text": (c.get("body") or "")[:1500],
                          "link": c.get("html_url")} for c in comments[-COMMENTS:]]}


@tool("github", "read", "Search the issues and pull requests the owner is part of (wrote, was assigned, commented on).",
      {"query": "Words, or GitHub search terms such as is:open is:pr repo:owner/name"})
def github_search_mine(query):
    me = gateway.request("github", "GET", "/user").get("login", "")
    if not me:
        raise RuntimeError("could not read who you are on GitHub")
    r = gateway.request("github", "GET", "/search/issues",
                        query={"q": f"involves:{me} {query}", "per_page": 20, "sort": "updated"})
    return {"found": r.get("total_count", 0), "items": [
        {"repo": (i.get("repository_url") or "").split("/repos/")[-1], "number": i.get("number"), "title": i.get("title"),
         "state": i.get("state"), "is_pull_request": "pull_request" in i, "author": _who(i),
         "updated": (i.get("updated_at") or "")[:10], "link": i.get("html_url")} for i in r.get("items") or []]}


@tool("github", "write", "Comment on a GitHub issue or pull request, as the owner.",
      {"repo": "owner/name", "number": "The issue or PR number", "text": "The comment, exactly as it will appear"},
      preview=lambda a: f"Comment on github.com/{_repo(a['repo'])} #{_num(a['number'])}, as you:\n\n{a['text']}")
def github_comment(repo, number, text):
    r = gateway.request("github", "POST", f"/repos/{_repo(repo)}/issues/{_num(number)}/comments", {"body": text})
    return {"link": r.get("html_url")}


@tool("github", "write", "Open a new GitHub issue, as the owner.",
      {"repo": "owner/name", "title": "The title", "body": "The description, exactly as it will appear"}, optional=["body"],
      preview=lambda a: f"New issue on github.com/{_repo(a['repo'])}, as you:\n\n"
                        f"Title: {a['title']}\n\n{a.get('body') or '(no description)'}")
def github_create_issue(repo, title, body=""):
    r = gateway.request("github", "POST", f"/repos/{_repo(repo)}/issues", {"title": title, "body": body})
    return {"link": r.get("html_url"), "number": r.get("number")}


def _reason(reason):
    reason = (reason or "completed").strip().lower().replace(" ", "_")
    if reason not in ("completed", "not_planned"):
        raise ValueError("reason must be completed or not_planned")
    return reason


@tool("github", "write", "Close a GitHub issue.",
      {"repo": "owner/name", "number": "The issue number", "reason": "completed (default) or not_planned"}, optional=["reason"],
      preview=lambda a: f"Close github.com/{_repo(a['repo'])} #{_num(a['number'])} as {_reason(a.get('reason'))}")
def github_close_issue(repo, number, reason="completed"):
    r = gateway.request("github", "PATCH", f"/repos/{_repo(repo)}/issues/{_num(number)}",
                        {"state": "closed", "state_reason": _reason(reason)})
    return {"link": r.get("html_url"), "state": r.get("state")}
