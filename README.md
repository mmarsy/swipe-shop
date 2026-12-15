# Vinted catalogue scraper

This project reads public Vinted Poland catalogue pages and emits normalized offer cards for the recommendation prototype. It makes one bounded public-page request per run and does not sign in or attempt to bypass access controls.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

## Terminal entry point

```powershell
vinted-scrape "kurtka adidas" --limit 10
vinted-scrape --url "https://www.vinted.pl/catalog/1908-striukes" --json offers.json
```

Use `--json -` to print the normalized records as JSON to stdout. Each record includes a stable Vinted item ID, title, optional brand/size/condition, seller's listed price and currency, a separately labeled buyer total when shown, image and listing URLs, and the observation time. Vinted public cards do not establish authoritative stock, so `availability` is `unknown`.

## Visual verification interface

```powershell
streamlit run vinted_scraper/web.py
```

Enter search terms or a public `/catalog` URL, fetch a bounded result set, view cards, open listings, inspect normalized data, and download JSON.

## Data notes

The offer price is the seller's item price, not the buyer-protection-inclusive total. Offers are unique second-hand listings, so there is no SKU/variant stock assertion. Treat every scrape as a snapshot and recheck listing state and price before any cart or checkout action. Keep request volume low and comply with Vinted's current terms and applicable policies.
