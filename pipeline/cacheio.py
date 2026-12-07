"""Download a public file, and fall back to a cached sample if the network fails."""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from pathlib import Path

from pipeline.sources import USER_AGENT


class FetchError(RuntimeError):
    """A download failed and no cached sample is available."""


def offline_mode() -> bool:
    return os.environ.get("COVARIATE_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def fetch_bytes(
    url: str,
    cache_path: Path,
    timeout: int = 90,
    loader=None,
) -> tuple[bytes, str]:
    """Return ``(payload, how)`` where ``how`` is ``live`` or ``cache``.

    ``loader`` replaces the HTTP call in tests. It receives the URL and
    returns bytes, or raises if the network should be treated as down.
    """
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def live() -> bytes:
        if loader is not None:
            return loader(url)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
        except urllib.error.URLError as exc:
            raise RuntimeError(exc) from exc
        if payload is None or len(payload) < 20:
            raise RuntimeError(f"response was too small ({0 if payload is None else len(payload)} bytes)")
        if payload.lstrip()[:1] == b"<" and b"html" in payload[:300].lower():
            raise RuntimeError("response was an HTML error page, not data")
        return payload

    if not offline_mode():
        try:
            payload = live()
            cache_path.write_bytes(payload)
            return payload, "live"
        except Exception as exc:
            if cache_path.exists() and cache_path.stat().st_size > 20:
                print(
                    f"WARNING: live download failed ({exc}). "
                    f"Using cached sample: {cache_path}"
                )
                return cache_path.read_bytes(), "cache"
            raise FetchError(
                f"Live download failed and no cached sample is available.\n"
                f"  url: {url}\n  cache: {cache_path}\n  error: {exc}"
            ) from exc

    if cache_path.exists() and cache_path.stat().st_size > 20:
        print(f"Offline mode: using cached sample {cache_path}.")
        return cache_path.read_bytes(), "cache"
    raise FetchError(
        f"Offline mode is on, and there is no cached sample at {cache_path}."
    )
