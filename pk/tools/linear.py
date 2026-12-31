"""Linear issues, over GraphQL. Schema: https://github.com/linear/linear/blob/master/packages/sdk/src/schema.graphql"""
import re

from . import tool
from ._util import LIMIT, call, count, cut, fail, header, one, shown, tidy

FIND = """query($term: String!, $first: Int) { searchIssues(term: $term, first: $first) { nodes {
 identifier title description url dueDate state { name } assignee { name } team { key } } } }"""
TEAM = "query($key: String!) { teams(first: 1, filter: { key: { eq: $key } }) { nodes { id key name } } }"
CREATE = "mutation($input: IssueCreateInput!) { issueCreate(input: $input) { success issue { identifier url } } }"
COMMENT = "mutation($input: CommentCreateInput!) { commentCreate(input: $input) { success comment { id url } } }"


def _ask(query, **variables):
    r = call("linear", "POST", "/graphql", {"query": query, "variables": variables})
    if r.get("errors"):  # GraphQL errors can come with a 200
        raise fail("linear", r["errors"][0].get("message") or "it refused the request")
    return r.get("data") or {}


@tool("linear", "read", "Find Linear issues by words or a description.", {"query": "Words to look for", "limit": LIMIT}, ["limit"])
def linear_find(query, limit=""):
    n = count(limit)
    nodes = (_ask(FIND, term=query[:1024], first=n).get("searchIssues") or {}).get("nodes") or []
    return [tidy(id=i.get("identifier"), title=i.get("title"), state=(i.get("state") or {}).get("name"),
                 assignee=(i.get("assignee") or {}).get("name"), team=(i.get("team") or {}).get("key"), due=i.get("dueDate"),
                 about=cut(i.get("description"), 500), url=i.get("url")) for i in nodes[:n]]


@tool("linear", "write", "Create a Linear issue in a team.",
      {"team": "Team key, the letters before the number in an issue id, like ENG", "title": "Issue title", "text": "Description, Markdown"},
      ["text"], preview=lambda a: f"New Linear issue in team {one(a['team'])}\nTitle: {shown(header, a['title'], 'title')}"
      + ("\n\n" + a["text"] if a.get("text") else ""))
def linear_create(team, title, text=""):
    key, title = team.strip().upper(), header(title, "title")
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,9}", key):
        raise ValueError("team must be a team key like ENG")
    found = (_ask(TEAM, key=key).get("teams") or {}).get("nodes") or []
    if not found:
        raise fail("linear", f"no team {key} that this key can see")
    r = _ask(CREATE, input=tidy(teamId=found[0]["id"], title=title, description=text)).get("issueCreate") or {}
    if not r.get("success"):
        raise fail("linear", "the issue was not created")
    return tidy(created=True, id=(r.get("issue") or {}).get("identifier"), url=(r.get("issue") or {}).get("url"))


@tool("linear", "write", "Comment on a Linear issue.", {"issue": "Issue id like ENG-12", "text": "The comment, Markdown"},
      preview=lambda a: f"Comment on Linear issue {one(a['issue'])}:\n\n{a['text']}")
def linear_comment(issue, text):
    issue = issue.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,9}-\d{1,9}", issue):
        raise ValueError("issue must look like ENG-12")
    r = _ask(COMMENT, input={"issueId": issue, "body": text}).get("commentCreate") or {}
    if not r.get("success"):
        raise fail("linear", "the comment was not added")
    return tidy(commented=True, id=(r.get("comment") or {}).get("id"), url=(r.get("comment") or {}).get("url"))
