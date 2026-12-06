"""
Tests for the spotapi secret-fetch workaround (no network).
"""

import pytest

spotapi_client = pytest.importorskip("spotapi.client")

from otofetch.utils import spotify  # pylint: disable=wrong-import-position


def test_failed_secret_fetch_is_cached(monkeypatch):
    calls = []

    def failing_fetch():
        calls.append(1)
        if spotapi_client._secret_cache and spotapi_client.time.time() < spotapi_client._cache_expiry:
            return spotapi_client._secret_cache
        return spotapi_client._FALLBACK_SECRET

    monkeypatch.setattr(spotapi_client, "get_latest_totp_secret", failing_fetch)
    monkeypatch.setattr(spotapi_client, "_secret_cache", None)
    monkeypatch.setattr(spotapi_client, "_cache_expiry", -1)

    spotify._cache_spotapi_secret_failures()  # pylint: disable=protected-access

    assert spotapi_client.get_latest_totp_secret() is spotapi_client._FALLBACK_SECRET
    assert spotapi_client._secret_cache is spotapi_client._FALLBACK_SECRET
    assert spotapi_client._cache_expiry > spotapi_client.time.time()

    # patching twice must not wrap twice
    patched = spotapi_client.get_latest_totp_secret
    spotify._cache_spotapi_secret_failures()  # pylint: disable=protected-access
    assert spotapi_client.get_latest_totp_secret is patched


def test_query_hashes_shared_between_clients(monkeypatch):
    base_client = spotapi_client.BaseClient
    fetches = []

    def slow_fetch(self):
        fetches.append(1)
        self.raw_hashes = "hashes"

    monkeypatch.setattr(base_client, "get_sha256_hash", slow_fetch)
    monkeypatch.setitem(spotify._spotapi_hash_cache, "value", None)  # pylint: disable=protected-access
    monkeypatch.setitem(spotify._spotapi_hash_cache, "expires", 0.0)  # pylint: disable=protected-access

    spotify._cache_spotapi_hashes()  # pylint: disable=protected-access

    first, second = object.__new__(base_client), object.__new__(base_client)
    first.get_sha256_hash()
    second.get_sha256_hash()

    assert len(fetches) == 1
    assert second.raw_hashes == "hashes"

    # expired cache fetches again
    monkeypatch.setitem(spotify._spotapi_hash_cache, "expires", 0.0)  # pylint: disable=protected-access
    object.__new__(base_client).get_sha256_hash()
    assert len(fetches) == 2
