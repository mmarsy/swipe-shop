from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from .db import SessionLocal, initialize_database
from .marketplaces import EbayScraper
from .scraper import ScrapeError, VintedScraper
from .service import store_offers


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search supported marketplaces and save offers as pages arrive")
    parser.add_argument("query", nargs="?", default="", help="Search text (for example: kurtka adidas)")
    parser.add_argument("--url", help="A public catalogue/search URL for one supported marketplace")
    parser.add_argument("--limit", type=int, default=100, help="Maximum offers per marketplace (1-500; default: 100)")
    parser.add_argument("--unbounded", action="store_true", help="Ignore --limit; save pages until fetching fails or pages stop yielding new offers")
    parser.add_argument("--json", dest="json_path", help="Also write normalized JSON to this path (or - for stdout)")
    parser.add_argument("--source", choices=("all", "vinted", "ebay", "allegro"), default="all", help="Marketplace to search (default: all supported sources)")
    return parser


def _sources(query: str, url: str | None, selected: str, limit: int | None):
    if selected == "allegro":
        raise ValueError("Allegro is not available as a public scraper: its public offer-search API is unavailable and its rules restrict offer-data extraction")
    if url:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host == "www.vinted.pl":
            if selected not in {"all", "vinted"}:
                raise ValueError("The supplied URL is a Vinted URL; use --source vinted")
            selected = "vinted"
        elif EbayScraper.supports_url(url):
            if selected not in {"all", "ebay"}:
                raise ValueError("The supplied URL is an eBay URL; use --source ebay")
            selected = "ebay"
        elif host.endswith("allegro.pl") or host == "allegro.pl":
            raise ValueError("Allegro is not available as a public scraper: its public offer-search API is unavailable and its rules restrict offer-data extraction")
        else:
            raise ValueError("URL host is not a supported Vinted or eBay marketplace")

    names = ("vinted", "ebay") if selected == "all" else (selected,)
    for name in names:
        if name == "vinted":
            yield name, VintedScraper().iter_pages(query, category_url=url, limit=limit)
        else:
            yield name, EbayScraper().iter_pages(query, search_url=url, limit=limit)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.limit <= 500:
        print("Error: --limit must be between 1 and 500", file=sys.stderr)
        return 2
    if args.unbounded and args.json_path:
        print("Error: --json cannot be used with --unbounded; offers are committed continuously to the database.", file=sys.stderr)
        return 2

    limit = None if args.unbounded else args.limit
    try:
        sources = list(_sources(args.query, args.url, args.source, limit))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if not sources:
        print("Error: no marketplace selected", file=sys.stderr)
        return 2

    initialize_database()
    db = SessionLocal()
    active = list(sources)
    collected = []
    totals: dict[str, int] = {name: 0 for name, _ in sources}
    progress_stream = sys.stderr if args.json_path == "-" else sys.stdout
    try:
        while active:
            next_round = []
            for name, pages in active:
                try:
                    offers = next(pages)
                except StopIteration:
                    continue
                except (ValueError, ScrapeError) as exc:
                    print(f"{name}: stopped: {exc}", file=sys.stderr)
                    continue

                stored = store_offers(db, offers, args.query)
                totals[name] += stored
                collected.extend(offers)
                print(f"{name}: stored {stored} offers ({totals[name]} total)", file=progress_stream, flush=True)
                next_round.append((name, pages))
            active = next_round
    finally:
        db.close()

    total = sum(totals.values())
    if args.json_path:
        rendered = json.dumps([offer.model_dump(mode="json") for offer in collected], ensure_ascii=False, indent=2)
        if args.json_path == "-":
            print(rendered)
        else:
            path = Path(args.json_path)
            path.write_text(rendered + "\n", encoding="utf-8")
            print(f"Wrote {len(collected)} offers to {path}")

    if not total:
        print("Error: no offers were stored", file=sys.stderr)
        return 2
    summary_stream = sys.stderr if args.json_path == "-" else sys.stdout
    print("Stored " + ", ".join(f"{count} {name}" for name, count in totals.items() if count), file=summary_stream)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
