# Marketplace source support

`scrape` currently supports Vinted's public catalogue pages and eBay through the official Browse API. eBay's API supports the Poland marketplace (`EBAY_PL`) and application access tokens. Configure `EBAY_CLIENT_ID` and `EBAY_CLIENT_SECRET` to use it.

Other candidates checked:

- **Allegro**: `robots.txt` disallows `/offer/`, `/z-drugiej-reki`, multi-search, and several filtered category URLs, while leaving some basic search URLs uncited by a disallow rule. That is crawler guidance, not permission: Allegro's terms prohibit automated scraping/extraction without consent, and its developer forum says the public `GET /offers/listing` search resource is no longer available. The general scraper therefore does not fall back to HTML scraping. See [robots.txt](https://allegro.pl/robots.txt), [Allegro terms](https://allegro.pl/regulamin), [API discussion](https://github.com/allegro/allegro-api/issues/14140), and [REST API rules](https://developer.allegro.pl/rules).
- **Etsy**: the Open API has a marketplace-wide active-listings endpoint, but new apps are seller-only; broader access requires an existing approved app and manual Commercial Access approval. See [Etsy access levels](https://developers.etsy.com/documentation/) and [active-listings API reference](https://developers.etsy.com/documentation/reference).
- **OLX**: OLX provides a developer API with an application registration process, while its site terms restrict automated extraction. It is not enabled as an anonymous public-page scraper. See [OLX API access](https://developer.olx.pl/docs/getting-access-to-api) and [OLX terms](https://www.olxgroup.com/terms-of-use-2/).
- **Depop**: its terms expressly prohibit scraping and other automated access without prior written permission. See [Depop Terms of Service](https://depophelp.zendesk.com/hc/en-gb/articles/360001773148-Terms-of-Service).

These are platform access constraints, not technical limitations in the provider interface. Add another provider only through an access method the platform authorizes.
