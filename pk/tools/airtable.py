"""Airtable records. https://airtable.com/developers/web/api"""
import json

from . import tool
from ._util import LIMIT, call, count, cut, one, seg, tidy

BASE, TABLE = r"app[A-Za-z0-9]{6,30}", r"tbl[A-Za-z0-9]{6,30}"


def _value(v):
    """A cell as something short: attachments become file names, people and linked records their name or id."""
    if isinstance(v, list):
        return [_value(x) for x in v[:20]]
    if isinstance(v, dict):
        return v.get("filename") or v.get("name") or v.get("email") or cut(json.dumps(v, ensure_ascii=False), 200)
    return cut(v, 1000) if isinstance(v, str) else v


def _path(base, table):
    return f"/v0/{seg(base, 'base', BASE)}/{seg(table, 'table', TABLE)}"


def _link(base, table, record):
    return f"https://airtable.com/{base.strip()}/{table.strip()}/{record}" if record else None


@tool("airtable", "read", "List Airtable bases, or the tables and fields of one base: use first, to get ids and exact field names.",
      {"base": "Base id like app...; leave out to list the bases"}, ["base"])
def airtable_tables(base=""):
    if not base.strip():
        r = call("airtable", "GET", "/v0/meta/bases")
        return [{"id": b.get("id"), "name": b.get("name")} for b in (r.get("bases") or [])[:50]]
    r = call("airtable", "GET", f"/v0/meta/bases/{seg(base, 'base', BASE)}/tables")
    return [{"id": t.get("id"), "name": t.get("name"), "fields": [f"{f.get('name')} ({f.get('type')})" for f in (t.get("fields") or [])[:50]]}
            for t in (r.get("tables") or [])[:50]]


@tool("airtable", "read", "Find Airtable records where a field contains some text; without field and text, the first records.",
      {"base": "Base id, app...", "table": "Table id, tbl...", "field": "Exact field name to look in", "text": "Text it must contain",
       "limit": LIMIT}, ["field", "text", "limit"])
def airtable_find(base, table, field="", text="", limit=""):
    n, field, text = count(limit), field.strip(), " ".join(text.split())
    q = {"maxRecords": n, "pageSize": n}
    if bool(field) != bool(text):
        raise ValueError("field and text go together")
    if field:
        if any(c in field for c in "{}\\\n\r"):
            raise ValueError("field is not a valid field name")
        # the text sits inside a quoted string in a formula, so a quote in it must not end that string
        quoted = text.replace("\\", "\\\\").replace('"', '\\"')
        q["filterByFormula"] = f'FIND(LOWER("{quoted}"), LOWER({{{field}}} & ""))'
    r = call("airtable", "GET", _path(base, table), query=q)
    return [{"id": x.get("id"), "link": _link(base, table, x.get("id")), "fields": {k: _value(v) for k, v in (x.get("fields") or {}).items()}}
            for x in (r.get("records") or [])[:n]]


def _fields(text):
    try:
        d = json.loads(text)
    except ValueError:
        d = None
    if not isinstance(d, dict) or not d:
        raise ValueError('fields must be a JSON object like {"Name": "Ravi", "Amount": 500}')
    return d


def _preview(a):
    try:
        rows = "\n".join(f"  {one(k)}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in _fields(a["fields"]).items())
    except ValueError as e:
        rows = f"[will be refused: {e}]\n{a['fields']}"
    return f"New Airtable record in base {one(a['base'])}, table {one(a['table'])}:\n{rows}"


@tool("airtable", "write", "Add one record to an Airtable table.",
      {"base": "Base id, app...", "table": "Table id, tbl...", "fields": 'JSON object of exact field names and values, like {"Name": "Ravi"}'},
      preview=_preview)
def airtable_add(base, table, fields):
    r = call("airtable", "POST", _path(base, table), {"records": [{"fields": _fields(fields)}]})
    made = (r.get("records") or [{}])[0].get("id")
    return tidy(created=True, id=made, link=_link(base, table, made))
