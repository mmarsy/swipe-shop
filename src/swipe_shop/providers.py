from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urlparse

from .marketplaces import EbayScraper
from .vinted import VintedScraper
from .models import Offer

SUPPORTED_SOURCES = ("vinted", "ebay")


def offer_sources(
    query: str,
    url: str | None,
    selected: str,
    limit: int | None,
) -> list[tuple[str, Iterator[list[Offer]]]]:
    if selected not in {"all", *SUPPORTED_SOURCES}:
        raise ValueError(f"Unsupported source: {selected}")
    names = list(SUPPORTED_SOURCES if selected == "all" else (selected,))
    if url:
        host = (urlparse(url).hostname or "").lower()
        if VintedScraper.supports_url(url):
            if selected not in {"all", "vinted"}:
                raise ValueError("The supplied URL is a Vinted catalogue URL; use --source vinted")
            names = ["vinted"]
        elif EbayScraper.supports_url(url):
            if selected not in {"all", "ebay"}:
                raise ValueError("The supplied URL is an eBay search URL; use --source ebay")
            names = ["ebay"]
        else:
            raise ValueError(f"Unsupported marketplace URL host: {host or '(missing)'}")

    sources: list[tuple[str, Iterator[list[Offer]]]] = []
    for name in names:
        if name == "vinted":
            sources.append((name, VintedScraper().iter_pages(query, category_url=url, limit=limit)))
        elif name == "ebay":
            sources.append((name, EbayScraper().iter_pages(query, search_url=url, limit=limit)))
    return sources
