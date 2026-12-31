"""Notes the agent can recall by meaning, in the owner's own Pinecone index. Pinecone embeds the text itself.

Remembering is a write: the index is the owner's, but the note leaves this Sprite and stays there until they delete it.
config.json: pinecone_index is the index name (default promise-keeper). The owner makes it once, with a "chunk_text" field
that has "embed" on: docs/CONNECTORS.md has the request. https://docs.pinecone.io/guides/search/integrated-embedding
"""
import datetime as dt
import uuid

from . import tool
from ._util import LIMIT, call, count, cut, one, seg, setting, tidy

HEAD = {"X-Pinecone-Api-Version": "2026-10"}  # the Documents API, which has integrated embedding


def _index():
    return setting("pinecone_index", "promise-keeper")


def _path():
    return f"/indexes/{seg(_index(), 'pinecone_index', '[a-z0-9-]{1,45}')}/namespaces/__default__/documents"


@tool("pinecone", "write", "Remember a note for later, such as a preference or a fact about a person.", {"text": "The note"},
      preview=lambda a: f"Save this note in your Pinecone index {one(_index())}:\n\n{a['text']}")
def pinecone_remember(text):
    if len(text) > 8000:
        raise ValueError(f"a note can be 8,000 characters at most, this is {len(text)}")
    note = {"_id": uuid.uuid4().hex, "chunk_text": text, "saved_on": dt.date.today().isoformat()}
    call("pinecone", "POST", _path() + "/upsert", {"documents": [note]}, HEAD)
    return {"saved": True, "id": note["_id"]}


@tool("pinecone", "read", "Recall saved notes that are close in meaning to a question.", {"query": "What to recall", "limit": LIMIT}, ["limit"])
def pinecone_recall(query, limit=""):
    n = count(limit)
    r = call("pinecone", "POST", _path() + "/search", {"top_k": n, "include_fields": ["chunk_text", "saved_on"],
                                                      "score_by": [{"type": "embed", "fields": ["chunk_text"], "query": query}]}, HEAD)
    return [tidy(id=m.get("_id"), text=cut(m.get("chunk_text"), 1000), saved_on=m.get("saved_on"), score=m.get("_score"))
            for m in (r.get("matches") or [])[:n]]
