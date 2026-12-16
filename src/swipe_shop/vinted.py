from __future__ import annotations

import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

from .errors import ScrapeError
from .models import Offer

BASE_URL = "https://www.vinted.pl"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_ITEM_ID = re.compile(r"product-item-id-(\d+)")
_PRICE = re.compile(r"(\d[\d\s.,]*)\s*(?:zł|PLN)", re.IGNORECASE)
_ATTRIBUTE = re.compile(
    r"(?:marka|brand|stan|condition|rozmiar|size|kolor|color|colour)\s*:\s*([^,·]+)",
    re.IGNORECASE,
)


class VintedScraper:
    """Fetch public Vinted Poland catalogue pages and normalize listing cards."""

    def __init__(self, timeout: float = 25.0) -> None:
        self.timeout = timeout

    @staticmethod
    def supports_url(url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme == "https"
            and (host == "vinted.pl" or host.endswith(".vinted.pl"))
            and parsed.path.startswith("/catalog")
        )

    def iter_pages(
        self,
        query: str = "",
        *,
        category_url: str | None = None,
        limit: int | None = 100,
    ) -> Iterator[list[Offer]]:
        if limit is not None and not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        if category_url:
            if not self.supports_url(category_url):
                raise ValueError("Category URL must be an https Vinted catalogue URL")
            base_url = category_url
        else:
            if not query.strip():
                raise ValueError("Provide search text or a Vinted catalogue URL")
            base_url = f"{BASE_URL}/catalog?{urlencode({'search_text': query.strip(), 'order': 'newest_first'})}"

        seen: set[str] = set()
        yielded = 0
        page = 1
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=True,
                headers={"User-Agent": _USER_AGENT, "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"},
            ) as client:
                while limit is None or yielded < limit:
                    response = client.get(self._page_url(base_url, page))
                    response.raise_for_status()
                    if not self._is_vinted_host(urlparse(str(response.url)).hostname):
                        raise ScrapeError("Vinted redirected away from its public site; refusing to parse the response")
                    page_offers = self._parse_page(response.text)
                    new_offers = [offer for offer in page_offers if offer.id not in seen]
                    if not new_offers:
                        break
                    if limit is not None:
                        new_offers = new_offers[: limit - yielded]
                    seen.update(offer.id for offer in new_offers)
                    yielded += len(new_offers)
                    yield new_offers
                    page += 1
        except httpx.HTTPError as exc:
            raise ScrapeError(f"Vinted catalogue request failed: {exc}") from exc

    @staticmethod
    def _is_vinted_host(host: str | None) -> bool:
        host = (host or "").lower()
        return host == "vinted.pl" or host.endswith(".vinted.pl")

    @staticmethod
    def _page_url(url: str, page: int) -> str:
        parsed = urlparse(url)
        query = parse_qs(parsed.query, keep_blank_values=True)
        query["page"] = [str(page)]
        return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))

    @classmethod
    def _parse_page(cls, html: str) -> list[Offer]:
        soup = BeautifulSoup(html, "html.parser")
        title_node = soup.find("title")
        page_title = title_node.get_text(" ", strip=True) if title_node else ""
        category = re.sub(r"\s*\|\s*Vinted\s*$", "", page_title, flags=re.IGNORECASE).strip()
        if category.lower() in {"", "vinted", "przedmioty", "items"}:
            category = None

        offers: list[Offer] = []
        cards = soup.select('[data-testid^="product-item-id-"]:not([data-testid*="--"])')
        # Older catalogue markup used a product-item class instead of test IDs.
        if not cards:
            cards = soup.select("div.feed-grid__item")
        for card in cards:
            offer = cls._parse_card(card, category)
            if offer is not None:
                offers.append(offer)
        if not offers and ("challenge" in page_title.lower() or "captcha" in html[:5000].lower()):
            raise ScrapeError("Vinted returned a challenge page instead of catalogue listings")
        return offers

    @staticmethod
    def _parse_card(card, category: str | None) -> Offer | None:
        testid = card.get("data-testid", "")
        id_match = _ITEM_ID.search(testid)
        link = card.select_one('a[href*="/items/"]')
        image = card.find("img")
        if not id_match and link:
            path_match = re.search(r"/items/(\d+)", urlparse(link.get("href", "")).path)
            id_match = path_match
        if not id_match or not link or not image:
            return None

        image_url = image.get("src") or image.get("data-src")
        if not image_url or image_url.startswith("data:"):
            return None
        alt = image.get("alt", "")
        visible_text = card.get_text(" ", strip=True)
        price_node = card.select_one('[data-testid$="--price-text"]')
        price_text = price_node.get_text(" ", strip=True) if price_node else visible_text
        match = _PRICE.search(price_text)
        if not match:
            return None
        amount_text = match.group(1).replace(" ", "").replace("\u00a0", "")
        if "," in amount_text:
            amount_text = amount_text.replace(".", "").replace(",", ".")
        try:
            price = Decimal(amount_text)
        except InvalidOperation:
            return None
        if price <= 0:
            return None

        attributes: dict[str, str] = {}
        brand = None
        for found in _ATTRIBUTE.finditer(alt):
            label = found.group(0).split(":", 1)[0].strip().lower()
            value = found.group(1).strip()
            if label in {"marka", "brand"}:
                brand = value
            elif value:
                key = {"stan": "condition", "rozmiar": "size", "kolor": "color", "colour": "color"}.get(label, label)
                attributes[key] = value

        title = alt.split(",", 1)[0].strip() if alt else ""
        if not title:
            title_node = card.select_one('[data-testid*="title"], h3, h2')
            title = title_node.get_text(" ", strip=True) if title_node else ""
        if not title:
            return None

        offer_path = link.get("href", "")
        offer_url = urljoin(BASE_URL, offer_path)
        if not VintedScraper._is_vinted_host(urlparse(offer_url).hostname):
            return None
        return Offer(
            id=f"vinted:{id_match.group(1)}",
            source="vinted",
            title=title,
            brand=brand,
            category=category,
            attributes=attributes,
            price_amount=price,
            currency="PLN",
            image_urls=[urljoin(BASE_URL, image_url)],
            offer_url=offer_url,
            availability="unknown",
        )
