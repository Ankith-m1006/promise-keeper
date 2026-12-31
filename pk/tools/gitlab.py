"""GitLab.com issues. https://docs.gitlab.com/api/issues/ and https://docs.gitlab.com/api/notes/"""
import re

from . import tool
from ._util import call, cut, one, seg, tidy

PARAMS = {"project": "Project path like group/project", "issue": "Issue number, as in #12"}


def _path(project, issue):
    """The issue's API path. A project path has slashes by nature: each part is checked, then joined as GitLab wants it (%2F)."""
    parts = project.strip().split("/")
    if len(parts) < 2 and not project.strip().isdigit():
        raise ValueError("project must look like group/project")
    parts = [seg(p, "project", r"[\w.-]+") for p in parts]
    return f"/api/v4/projects/{'%2F'.join(parts)}/issues/{seg(issue.strip().lstrip('#'), 'issue', '[0-9]{1,10}')}"


@tool("gitlab", "read", "Read a GitLab issue with its latest comments.", PARAMS)
def gitlab_issue(project, issue):
    path = _path(project, issue)
    i = call("gitlab", "GET", path)
    notes = call("gitlab", "GET", path + "/notes", query={"activity_filter": "only_comments", "sort": "desc", "per_page": 10}) or []
    return tidy(title=i.get("title"), state=i.get("state"), author=(i.get("author") or {}).get("username"), due=i.get("due_date"),
                assignees=[a.get("username") for a in i.get("assignees") or []], labels=i.get("labels"), text=cut(i.get("description")),
                url=i.get("web_url"), newest_comments=[{"author": (n.get("author") or {}).get("username"), "time": n.get("created_at"),
                                                       "text": cut(n.get("body"), 1000)} for n in notes[:10] if not n.get("system")])


@tool("gitlab", "write", "Comment on a GitLab issue.", dict(PARAMS, text="The comment, Markdown"),
      preview=lambda a: f"Comment on GitLab issue {one(a['project'].strip())}#{one(a['issue'].strip().lstrip('#'))}, in your name:\n\n{a['text']}")
def gitlab_comment(project, issue, text):
    path = _path(project, issue)
    if re.search(r"(?m)^\s*/[A-Za-z]", text):  # /close, /merge and so on would run as commands instead of being posted
        raise ValueError("a line starting with / is a GitLab command, not a comment: reword it")
    r = call("gitlab", "POST", path + "/notes", {"body": text})
    link = f"https://gitlab.com/{project.strip()}/-/issues/{issue.strip().lstrip('#')}#note_{r.get('id')}"
    return tidy(commented=True, id=r.get("id"), link=link if r.get("id") and "/" in project else None)
