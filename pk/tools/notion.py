"""Notion pages shared with the connection. https://developers.notion.com/reference"""
from . import tool
from ._util import LIMIT, call, count, cut, header, one, seg, shown, tidy

HEAD = {"Notion-Version": "2026-03-11"}  # required on every request
ID = r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"


def _title(page):
    for p in (page.get("properties") or {}).values():
        if isinstance(p, dict) and p.get("type") == "title":
            return "".join(t.get("plain_text") or "" for t in p.get("title") or [])
    return ""


def _link(page):
    return "https://www.notion.so/" + seg(page, "page", ID).replace("-", "")


def _blocks(text):
    """One paragraph per line, plain text. Notion takes 2,000 characters per run and 100 blocks per request."""
    lines = text.strip("\n").split("\n")
    if len(lines) > 100:
        raise ValueError(f"too long for Notion: 100 lines at most, this is {len(lines)}")
    return [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [
        {"type": "text", "text": {"content": line[i:i + 2000]}} for i in range(0, len(line), 2000)]}} for line in lines]


@tool("notion", "read", "Find Notion pages by title among the pages shared with this agent.",
      {"query": "Words in the page title", "limit": LIMIT}, ["limit"])
def notion_search(query, limit=""):
    n = count(limit)
    r = call("notion", "POST", "/v1/search", {"query": query, "page_size": n, "filter": {"property": "object", "value": "page"}}, HEAD)
    return [tidy(id=p.get("id"), title=_title(p) or "Untitled", url=p.get("url"), edited=p.get("last_edited_time"))
            for p in (r.get("results") or [])[:n]]


@tool("notion", "read", "Read a Notion page as text.", {"page": "Page id from notion_search"})
def notion_read(page):
    r = call("notion", "GET", f"/v1/pages/{seg(page, 'page', ID)}/markdown", headers=HEAD, query={"markdown_version": "v2"})
    return tidy(id=page.strip(), url=_link(page), text=cut(r.get("markdown")), incomplete=bool(r.get("truncated")) or None)


@tool("notion", "write", "Create a Notion page under an existing page.",
      {"parent": "Id of the page it goes under, from notion_search", "title": "Page title",
       "text": "The page, plain text, one paragraph per line"},
      preview=lambda a: f"New Notion page under {shown(_link, a['parent'])}\nTitle: {shown(header, a['title'], 'title')}\n\n{a['text']}")
def notion_create_page(parent, title, text):
    seg(parent, "parent", ID)
    r = call("notion", "POST", "/v1/pages", {
        "parent": {"page_id": parent.strip()}, "properties": {"title": [{"text": {"content": header(title, "title")}}]},
        "children": _blocks(text)}, HEAD)
    return tidy(created=True, id=r.get("id"), url=r.get("url"))


@tool("notion", "write", "Add text at the end of a Notion page.",
      {"page": "Page id from notion_search", "text": "The text, plain, one paragraph per line"},
      preview=lambda a: f"Add to the end of Notion page {shown(_link, a['page'])}:\n\n{a['text']}")
def notion_append(page, text):
    call("notion", "PATCH", f"/v1/blocks/{seg(page, 'page', ID)}/children", {"children": _blocks(text)}, HEAD)
    return {"added": True, "id": page.strip(), "url": _link(page)}
