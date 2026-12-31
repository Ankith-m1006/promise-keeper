"""GitHub comments as a promise source: "I'll fix this by Friday" in an issue or PR.

Mine: comments I wrote. To me: comments others wrote on issues I opened.
Uses the GitHub connector (REST API paths, forwarded by the Sprites gateway).
"""
from .. import gateway


def messages(since):
    """since: YYYY-MM-DD. Returns message dicts for pk.extract."""
    me = gateway.request("github", "GET", "/user").get("login", "")
    out = []
    seen = set()
    for q, mine in ((f"commenter:{me} updated:>={since}", True), (f"author:{me} updated:>={since}", False)):
        found = gateway.request("github", "GET", "/search/issues", query={"q": q, "per_page": 30})
        for issue in found.get("items", []):
            num, repo = issue.get("number"), issue.get("repository_url", "").split("/repos/")[-1]
            path = f"/repos/{repo}/issues/{num}/comments"
            for c in gateway.request("github", "GET", path, query={"since": since + "T00:00:00Z"}) or []:
                if c.get("id") in seen:
                    continue
                author = (c.get("user") or {}).get("login", "")
                if mine != (author == me):
                    continue
                seen.add(c.get("id"))
                out.append({
                    "id": f"gh{c.get('id')}",
                    "source": "github",
                    "from": author,
                    "to": _audience(issue, repo, num, me) if mine else me,
                    "date": c.get("created_at", "")[:10],
                    "subject": f"{repo}#{num} {issue.get('title', '')}",
                    "text": c.get("body", ""),
                    "link": c.get("html_url", ""),
                    "mine": mine,
                })
    return out


def _audience(issue, repo, num, me):
    """Who a promise in a comment is made to: the issue's author, or everyone there when it is my own issue."""
    author = (issue.get("user") or {}).get("login", "")
    if author and author != me:
        return author
    return f"everyone on {repo.split('/')[-1]}#{num}"
