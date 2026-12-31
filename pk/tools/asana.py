"""Asana tasks. config.json: asana_workspace is the workspace gid, needed only if the owner has more than one.
https://github.com/Asana/openapi/blob/master/defs/asana_oas.yaml"""
from . import tool
from ._util import LIMIT, as_day, call, count, cut, fail, header, one, seg, setting, shown, tidy

GID = r"\d{1,30}"


def _workspace():
    chosen = setting("asana_workspace")
    if chosen:
        return seg(chosen, "asana_workspace", GID)
    found = call("asana", "GET", "/api/1.0/workspaces", query={"limit": 10}).get("data") or []
    if len(found) == 1:
        return seg(found[0].get("gid"), "workspace", GID)
    raise fail("asana", "set asana_workspace in config.json to one of: " + ", ".join(f"{w.get('gid')} ({w.get('name')})" for w in found)
               if found else "this account has no workspace")


@tool("asana", "read", "Find Asana tasks by words in the name.", {"query": "Words in the task name", "limit": LIMIT}, ["limit"])
def asana_find(query, limit=""):
    n = count(limit)
    r = call("asana", "GET", f"/api/1.0/workspaces/{_workspace()}/typeahead", query={
        "resource_type": "task", "query": query, "count": n, "opt_fields": "name,completed,due_on,assignee.name,permalink_url"})
    return [tidy(id=t.get("gid"), name=cut(t.get("name"), 300), done=t.get("completed"), due=t.get("due_on"),
                 assignee=(t.get("assignee") or {}).get("name"), url=t.get("permalink_url")) for t in (r.get("data") or [])[:n]]


def _preview(a):
    lines = ["New Asana task, assigned to you", "Name: " + shown(header, a["name"], "name")]
    if a.get("due", "").strip():
        lines.append("Due: " + shown(as_day, a["due"], "due"))
    lines.append("Project: " + (one(a["project"].strip()) if a.get("project", "").strip() else "none, it goes in My tasks"))
    return "\n".join(lines) + ("\n\n" + a["text"] if a.get("text") else "")


@tool("asana", "write", "Create an Asana task assigned to the owner.",
      {"name": "Task name", "text": "Notes", "due": "Due date like 2027-01-31", "project": "Project gid (a number) to put it in"},
      ["text", "due", "project"], preview=_preview)
def asana_create(name, text="", due="", project=""):
    data = tidy(name=header(name, "name"), notes=text, due_on=as_day(due, "due").isoformat() if due.strip() else "",
                projects=[seg(project, "project", GID)] if project.strip() else [], assignee="me")
    data["workspace"] = _workspace()
    r = call("asana", "POST", "/api/1.0/tasks", {"data": data}).get("data") or {}
    return tidy(created=True, id=r.get("gid"), url=r.get("permalink_url"))


@tool("asana", "write", "Comment on an Asana task, in the owner's name.", {"task": "Task id from asana_find", "text": "The comment"},
      preview=lambda a: f"Comment on Asana task {one(a['task'])}, in your name (its followers are notified):\n\n{a['text']}")
def asana_comment(task, text):
    gid = seg(task, "task", GID)
    r = call("asana", "POST", f"/api/1.0/tasks/{gid}/stories", {"data": {"text": text}}).get("data") or {}
    return tidy(commented=True, id=r.get("gid"), task=gid)
