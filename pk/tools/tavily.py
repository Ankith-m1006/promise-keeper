"""Tavily web search. https://docs.tavily.com/documentation/api-reference/endpoint/search"""
from . import tool
from ._util import call, count, hits


@tool("tavily", "read", "Search the web for current facts or news, when the answer is not in the owner's own apps.",
      {"query": "What to look for", "limit": "How many results, 1 to 20 (default 10)"}, ["limit"])
def tavily_search(query, limit=""):
    n = count(limit, 20)
    r = call("tavily", "POST", "/search", {"query": query, "max_results": n, "search_depth": "basic"})
    return hits([(x.get("title"), x.get("url"), x.get("content")) for x in r.get("results") or []], n)
