"""The owner's Box: find and read files; save a text file or make a shared link after an OK."""
import re

from . import tool
from .. import box, gateway

MAX_READ = 200 * 1024
WHO = {"open": "anyone who has the link", "company": "people in your company who have the link",
       "collaborators": "only people already invited to it"}


def _id(x):
    x = x.strip()
    if not re.match(r"^[0-9]{1,20}$", x):
        raise ValueError(f"a Box id is a number, not {x[:40]!r}")
    return x


def _name(name):
    name = name.strip()
    if not name or len(name) > 200 or name in (".", "..") or re.search(r'[/\\"\x00-\x1f\x7f]', name):
        raise ValueError("a file name can't be empty, longer than 200 letters, or have slashes or double quotes in it")
    return name


def _row(e):
    return {"id": e.get("id"), "type": e.get("type"), "name": e.get("name"), "changed": (e.get("modified_at") or "")[:10],
            "link": f"https://app.box.com/{e.get('type')}/{e.get('id')}"}


@tool("box", "read", "Search the owner's Box for files and folders, by name or content.", {"query": "What to look for"})
def box_search(query):
    r = gateway.request("box", "GET", "/2.0/search", query={"query": query, "limit": 20, "fields": "id,type,name,modified_at"})
    return {"files": [_row(e) for e in r.get("entries") or []]}


@tool("box", "read", "List what is in a Box folder.", {"folder_id": "The folder id; leave out for the top folder"},
      optional=["folder_id"])
def box_list(folder_id="0"):
    r = gateway.request("box", "GET", f"/2.0/folders/{_id(folder_id or '0')}/items",
                        query={"limit": 200, "fields": "id,type,name,modified_at"})
    return {"files": [_row(e) for e in r.get("entries") or []]}


@tool("box", "read", "Read a text file from Box (txt, md, csv, json...). It can't read PDF, Word or images.",
      {"file_id": "The file id"})
def box_read(file_id):
    fid = _id(file_id)
    info = gateway.request("box", "GET", f"/2.0/files/{fid}", query={"fields": "name,size"})
    if (info.get("size") or 0) > MAX_READ:
        raise ValueError(f"{info.get('name')} is too big to read here (over {MAX_READ // 1024} KB)")
    data = gateway.request("box", "GET", f"/2.0/files/{fid}/content", raw=True)
    try:
        text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else str(data)
    except UnicodeDecodeError:
        raise ValueError(f"{info.get('name')} is not a text file")
    return {"name": info.get("name"), "text": text, "link": f"https://app.box.com/file/{fid}"}


@tool("box", "write", f'Save a text file in the owner\'s "{box.FOLDER}" folder in Box.',
      {"name": "File name, e.g. notes for Ravi.md", "text": "Everything in the file"},
      preview=lambda a: f"Save to Box, folder \"{box.FOLDER}\", file \"{_name(a['name'])}\" "
                        f"(if that file is there already, this becomes its new version):\n\n{a['text']}")
def box_save(name, text):
    r = box.upload(_name(name), text.encode("utf-8"))
    e = (r.get("entries") or [{}])[0]
    return {"link": f"https://app.box.com/file/{e['id']}" if e.get("id") else None}


def _access(a):
    a = (a or "open").strip().lower()
    if a not in WHO:
        raise ValueError("access must be open, company or collaborators")
    return a


def _share_preview(a):
    """The name comes from Box, not from the model, so the owner sees which file this really is."""
    fid = _id(a["file_id"])
    try:
        name = gateway.request("box", "GET", f"/2.0/files/{fid}", query={"fields": "name"}).get("name")
    except Exception:
        name = None
    return (f"Make a Box link to {'the file ' + repr(name) if name else 'a file whose name could not be read'} (id {fid}).\n"
            f"Who can open it: {WHO[_access(a.get('access'))]}")


@tool("box", "write", "Make a shared link to a Box file.",
      {"file_id": "The file id", "access": "open (default: anyone with the link), company, or collaborators"},
      optional=["access"], preview=_share_preview)
def box_share(file_id, access="open"):
    r = gateway.request("box", "PUT", f"/2.0/files/{_id(file_id)}", {"shared_link": {"access": _access(access)}},
                        query={"fields": "shared_link"})
    return {"link": (r.get("shared_link") or {}).get("url")}
