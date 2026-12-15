from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .scraper import ScrapeError, VintedScraper


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read public Vinted Poland catalogue offers")
    parser.add_argument("query", nargs="?", default="", help="Search text (for example: kurtka adidas)")
    parser.add_argument("--url", help="A public https://www.vinted.pl/catalog... URL")
    parser.add_argument("--limit", type=int, default=20, help="Maximum offers to return (1-100; default: 20)")
    parser.add_argument("--json", dest="json_path", help="Write normalized offer JSON to this path (or - for stdout)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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


if __name__ == "__main__":
    raise SystemExit(main())
