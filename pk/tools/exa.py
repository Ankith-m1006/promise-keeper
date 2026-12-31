"""Exa web search. https://exa.ai/docs/reference/search"""
from . import tool
from ._util import LIMIT, call, count, hits


@tool("exa", "read", "Search the web by meaning: good for finding a company, person, paper or page that fits a description.",
      {"query": "A description of what to find", "limit": LIMIT}, ["limit"])
def exa_search(query, limit=""):
    n = count(limit)
    r = call("exa", "POST", "/search", {"query": query, "numResults": n, "type": "auto", "contents": {"highlights": True}})
    return hits([(x.get("title"), x.get("url"), " ... ".join(x.get("highlights") or []) or x.get("text"))
                 for x in r.get("results") or []], n)
