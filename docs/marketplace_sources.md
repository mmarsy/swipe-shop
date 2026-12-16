# Marketplace source support

Offer ingestion supports Vinted's public Poland catalogue and eBay's official Browse API for the Poland marketplace (`EBAY_PL`). Vinted accepts text searches and catalogue URLs. eBay uses application access tokens, so configure `EBAY_CLIENT_ID` and `EBAY_CLIENT_SECRET`; if they are absent, eBay is skipped while other selected sources continue.

The importer can query both sources or select one with `--source`. The rest of the application consumes normalized marketplace offers, independent of their provider. Add new providers behind the same offer model and keep provider credentials and paging inside the ingestion boundary.
