from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .db import SessionLocal, initialize_database
from .scraper import ScrapeError, VintedScraper
from .service import store_offers


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read public Vinted Poland catalogue offers")
    parser.add_argument("query", nargs="?", default="", help="Search text (for example: kurtka adidas)")
    parser.add_argument("--url", help="A public https://www.vinted.pl/catalog... URL")
    parser.add_argument("--limit", type=int, default=100, help="Maximum offers to return (1-500; default: 100)")
    parser.add_argument("--unbounded", action="store_true", help="Ignore --limit; save pages to the database until fetching fails or pages stop yielding new offers")
    parser.add_argument("--json", dest="json_path", help="Write normalized offer JSON to this path (or - for stdout)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.unbounded:
        if args.json_path:
            print("Error: --json cannot be used with --unbounded; unbounded mode stores offers in the database.", file=sys.stderr)
            return 2
        return import_unbounded(args.query, args.url)

    try:
        offers = VintedScraper().scrape(args.query, category_url=args.url, limit=args.limit)
    except (ValueError, ScrapeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    payload = [offer.model_dump(mode="json") for offer in offers]
    if args.json_path:
        rendered = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.json_path == "-":
            print(rendered)
        else:
            path = Path(args.json_path)
            path.write_text(rendered + "\n", encoding="utf-8")
            print(f"Wrote {len(offers)} offers to {path}")
        return 0

    print(f"Retrieved {len(offers)} offers")
    for offer in offers:
        price = f"{offer.price_amount:.2f} {offer.currency}"
        total = f" (buyer total {offer.buyer_total_amount:.2f})" if offer.buyer_total_amount else ""
        print(f"- {offer.title} | {price}{total} | {offer.id}")
        print(f"  {offer.offer_url}")
    return 0


def import_unbounded(query: str, category_url: str | None) -> int:
    scraper = VintedScraper()
    initialize_database()
    db = SessionLocal()
    total = 0
    pages = 0
    try:
        for page_offers in scraper.iter_pages(query, category_url=category_url):
            stored = store_offers(db, page_offers, query)
            total += stored
            pages += 1
            print(f"Stored page {pages}: {stored} offers ({total} total)", flush=True)
    except (ValueError, ScrapeError) as exc:
        if total == 0:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Stopped after {total} offers: {exc}", file=sys.stderr)
    finally:
        db.close()

    if total:
        print(f"Stored {total} offers across {pages} pages")
        return 0
    print("Error: no offers were stored", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
