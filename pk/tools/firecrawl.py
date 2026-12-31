"""Firecrawl: one web page as text. https://docs.firecrawl.dev/api-reference/endpoint/scrape"""
from . import tool
from ._util import call, cut, fail, tidy, web_url


@tool("firecrawl", "read", "Read one public web page as text, for example a link someone sent or a search result.",
      {"url": "The page's full address"})
def firecrawl_read(url):
    u = web_url(url)
    r = call("firecrawl", "POST", "/v2/scrape", {"url": u, "formats": ["markdown"], "onlyMainContent": True})
    if not r.get("success"):
        raise fail("firecrawl", r.get("error") or "could not read that page")
    d = r.get("data") or {}
    m = d.get("metadata") or {}
    return tidy(title=m.get("title"), url=m.get("sourceURL") or u, text=cut(d.get("markdown")))
