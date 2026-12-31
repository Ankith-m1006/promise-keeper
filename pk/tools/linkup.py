"""Linkup web search. https://docs.linkup.so/pages/documentation/api-reference/endpoint/post-search"""
from . import tool
from ._util import call, count, hits


@tool("linkup", "read", "Search the web with a plain-language question and get source passages.",
      {"query": "The question", "limit": "How many results, 1 to 20 (default 10)"}, ["limit"])
def linkup_search(query, limit=""):
    n = count(limit, 20)
    r = call("linkup", "POST", "/v1/search", {"q": query, "depth": "fast", "outputType": "searchResults", "maxResults": n})
    return hits([(x.get("name"), x.get("url"), x.get("content")) for x in r.get("results") or []], n)
