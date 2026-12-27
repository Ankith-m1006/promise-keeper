"""Box holds the ledger: a 'Promise Keeper' folder with promises.json (the whole ledger) and one small note per
promise (the exact words and where they were said), so the proof lives in your own Box, not on the Sprite."""
import json
import os
import uuid

from . import gateway

FOLDER = "Promise Keeper"
_folder_id = None


def folder_id():
    global _folder_id
    if _folder_id:
        return _folder_id
    items = gateway.request("box", "GET", "/2.0/folders/0/items", query={"fields": "id,name,type", "limit": 1000})
    for it in items.get("entries", []):
        if it.get("type") == "folder" and it.get("name") == FOLDER:
            _folder_id = it["id"]
            return _folder_id
    made = gateway.request("box", "POST", "/2.0/folders", {"name": FOLDER, "parent": {"id": "0"}})
    _folder_id = made.get("id", "fake-folder")
    return _folder_id


def _files():
    items = gateway.request("box", "GET", f"/2.0/folders/{folder_id()}/items", query={"fields": "id,name", "limit": 1000})
    return {it["name"]: it["id"] for it in items.get("entries", [])}


def upload(name, data, existing=None):
    """Upload a new file, or a new version when the name already exists."""
    files = existing if existing is not None else _files()
    boundary = uuid.uuid4().hex
    attrs = {"name": name} if name in files else {"name": name, "parent": {"id": folder_id()}}
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"attributes\"\r\n\r\n{json.dumps(attrs)}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    path = f"/api/2.0/files/{files[name]}/content" if name in files else "/api/2.0/files/content"
    # Box uploads go to upload.box.com; the exact gateway path is checked on the Sprite (PK_BOX_UPLOAD_PREFIX).
    path = os.environ.get("PK_BOX_UPLOAD_PREFIX", "") + path
    return gateway.request("box", "POST", path, body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})


def note(p):
    who = "I promised" if p["direction"] == "mine" else f"{p['person']} promised me"
    return (f"{who}: {p['what']}\n"
            f"To/from: {p['person']}\nDue: {p.get('due') or 'no date given'} ({p.get('due_words') or '-'})\n"
            f"Said on {p['sent']} in {p['source']}: \"{p['quote']}\"\n"
            f"Subject: {p.get('subject', '')}\nLink: {p.get('link', '')}\nStatus: {p['status']}\n")


def sync(items, new):
    files = _files()
    upload("promises.json", json.dumps(items, indent=1, ensure_ascii=False).encode(), files)
    for p in new:
        upload(f"{p['sent']} {p['person'][:30]} {p['id']}.txt".replace("/", "-"), note(p).encode(), files)
