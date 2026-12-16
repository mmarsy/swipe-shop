class ScrapeError(RuntimeError):
    """Raised when a marketplace provider cannot return usable offers."""


class MarketplaceNotConfigured(ScrapeError):
    """Raised when a provider lacks credentials and should be skipped."""
