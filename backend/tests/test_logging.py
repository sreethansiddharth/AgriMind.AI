import logging


def test_request_addresses_with_api_keys_are_not_logged():
    """Gemini and data.gov.in take the key in the address, and httpx would log it at INFO."""
    import app.main  # noqa: F401
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
