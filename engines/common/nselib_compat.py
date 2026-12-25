"""HTTP compatibility helpers for nselib-backed NSE fetchers.

Some urllib3/brotli combinations used by the installed requests stack fail to
decode NSE's ``content-encoding: br`` responses (``ContentDecodingError``).
Stopping requests from advertising Brotli makes NSE serve gzip/deflate, which
decodes reliably, without changing any nselib call signatures.
"""

from __future__ import annotations


def disable_brotli() -> None:
    """Make ``requests``/nselib stop advertising Brotli (idempotent)."""
    try:
        import requests.sessions as sessions
        import requests.utils as utils
    except Exception:  # pragma: no cover - requests is always present with nselib
        return
    if getattr(utils.default_headers, "_nselib_no_brotli", False):
        return

    original = utils.default_headers

    def patched():
        headers = original()
        headers["Accept-Encoding"] = "gzip, deflate"
        return headers

    patched._nselib_no_brotli = True  # type: ignore[attr-defined]
    utils.default_headers = patched
    sessions.default_headers = patched
