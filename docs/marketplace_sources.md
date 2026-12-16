# Marketplace source support

Offer ingestion currently uses eBay's official Browse API for the Poland marketplace (`EBAY_PL`) and application access tokens. Configure `EBAY_CLIENT_ID` and `EBAY_CLIENT_SECRET` to import offers. An eBay search URL or a text query can be used.

The rest of the application consumes normalized marketplace offers, independent of their provider. Add new providers behind the same offer model and keep provider credentials and paging inside the ingestion boundary.
