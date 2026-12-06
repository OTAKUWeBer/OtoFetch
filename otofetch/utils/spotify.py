"""
Module for interacting with Spotify API.
To use this module, you must have a Spotify API key and Spotify API secret.

```python
import otofetch.utils.spotify
spotify.Spotify.init(client_id, client_secret)
```
"""

import json
import logging
import threading
import time
from typing import Any, Dict, Optional

import requests
from spotipy import Spotify
from spotipy.cache_handler import CacheFileHandler, MemoryCacheHandler
from spotipy.oauth2 import SpotifyClientCredentials, SpotifyOAuth
from SpotipyFree import Spotify as FreeSpotify

from otofetch.utils.config import get_cache_path, get_spotify_cache_path

__all__ = [
    "SpotifyError",
    "SpotifyClient",
    "save_spotify_cache",
]

logger = logging.getLogger(__name__)

OFFICIAL_API_ONLY_OPTIONS = {
    "auth_token": "--auth-token",
    "user_auth": "--user-auth",
    "use_cache_file": "--use-cache-file",
}


class SpotifyError(Exception):
    """
    Base class for all exceptions related to SpotifyClient.
    """


class _OfficialSpotifyClient(Spotify):
    """
    Spotipy-backed Spotify client used when the official API is requested.
    """

    cache: Dict[str, Optional[Dict]] = {}

    @classmethod
    def init(
        cls,
        client_id: str,
        client_secret: str,
        user_auth: bool = False,
        no_cache: bool = False,
        headless: bool = False,
        max_retries: int = 3,
        use_cache_file: bool = False,
        auth_token: Optional[str] = None,
        cache_path: Optional[str] = None,
    ) -> "_OfficialSpotifyClient":
        """
        Initializes the official SpotifyClient implementation.
        """

        credential_manager = None

        cache_handler = (
            CacheFileHandler(cache_path or get_cache_path())
            if not no_cache
            else MemoryCacheHandler()
        )
        if user_auth:
            credential_manager = SpotifyOAuth(
                client_id=client_id,
                client_secret=client_secret,
                redirect_uri="http://127.0.0.1:9900/",
                scope="user-library-read,user-follow-read,playlist-read-private",
                cache_handler=cache_handler,
                open_browser=not headless,
            )
        else:
            credential_manager = SpotifyClientCredentials(
                client_id=client_id,
                client_secret=client_secret,
                cache_handler=cache_handler,
            )

        if auth_token is not None:
            credential_manager = None

        client = cls(
            auth=auth_token,
            auth_manager=credential_manager,
            status_forcelist=(429, 500, 502, 503, 504, 404),
        )
        client.user_auth = user_auth
        client.no_cache = no_cache
        client.max_retries = max_retries
        client.use_cache_file = use_cache_file

        cache_file_loc = get_spotify_cache_path()
        if use_cache_file and cache_file_loc.exists():
            with open(cache_file_loc, "r", encoding="utf-8") as cache_file:
                client.cache = json.load(cache_file)
        elif use_cache_file:
            with open(cache_file_loc, "w", encoding="utf-8") as cache_file:
                json.dump(client.cache, cache_file)

        return client

    def _get(self, url, args=None, payload=None, **kwargs):
        """
        Overrides the get method of the SpotifyClient.
        Allows us to cache requests.
        """

        use_cache = not self.no_cache  # type: ignore # pylint: disable=E1101

        if args:
            kwargs.update(args)

        cache_key = None
        if use_cache:
            key_obj = dict(kwargs)
            key_obj["url"] = url
            key_obj["data"] = json.dumps(payload)
            cache_key = json.dumps(key_obj)
            if cache_key is None:
                cache_key = url
            if self.cache.get(cache_key) is not None:
                return self.cache[cache_key]

        response = None
        retries = self.max_retries  # type: ignore # pylint: disable=E1101
        while response is None:
            try:
                response = self._internal_call("GET", url, payload, kwargs)
            except (requests.exceptions.Timeout, requests.ConnectionError) as exc:
                retries -= 1
                if retries <= 0:
                    raise exc

        if use_cache and cache_key is not None:
            self.cache[cache_key] = response

        return response


def _init_official_spotify_client(**kwargs) -> _OfficialSpotifyClient:
    """
    Initialize the official Spotipy client.
    """

    return _OfficialSpotifyClient.init(**kwargs)


def _cache_spotapi_secret_failures() -> None:
    """
    SpotipyFree (through `spotapi`) downloads a TOTP secret from an external
    server before requests. When that server is slow or down, spotapi falls
    back to a built-in secret but does not remember the failure, so every
    request waits on the timeout again (~10 s, about 3 times per song).
    Remember the fallback for spotapi's normal cache period instead.
    """

    try:
        from spotapi import client as spotapi_client  # pylint: disable=import-outside-toplevel
    except ImportError:
        return

    original = getattr(spotapi_client, "get_latest_totp_secret", None)
    fallback = getattr(spotapi_client, "_FALLBACK_SECRET", None)
    if original is None or fallback is None or getattr(original, "_otofetch", False):
        return

    def get_latest_totp_secret():
        secret = original()
        if secret is fallback:
            spotapi_client._secret_cache = secret  # pylint: disable=protected-access
            spotapi_client._cache_expiry = (  # pylint: disable=protected-access
                time.time() + getattr(spotapi_client, "_CACHE_TTL", 15 * 60)
            )
        return secret

    get_latest_totp_secret._otofetch = True  # type: ignore[attr-defined]
    spotapi_client.get_latest_totp_secret = get_latest_totp_secret


_SPOTAPI_HASH_TTL = 30 * 60
_spotapi_hash_lock = threading.Lock()
_spotapi_hash_cache: Dict[str, Any] = {"value": None, "expires": 0.0}


def _cache_spotapi_hashes() -> None:
    """
    SpotipyFree creates a new spotapi client for every call (track, artist,
    album...), and each new client downloads ~77 Spotify web player JS files
    (~5 s) to find the GraphQL query hashes. Those don't change during a run,
    so share them between clients (and threads) for a while.
    """

    try:
        from spotapi.client import BaseClient  # pylint: disable=import-outside-toplevel
    except ImportError:
        return

    original = getattr(BaseClient, "get_sha256_hash", None)
    if original is None or getattr(original, "_otofetch", False):
        return

    def get_sha256_hash(self) -> None:
        with _spotapi_hash_lock:
            cached = _spotapi_hash_cache["value"]
            if cached is not None and time.time() < _spotapi_hash_cache["expires"]:
                self.raw_hashes = cached
                return

            original(self)
            _spotapi_hash_cache["value"] = self.raw_hashes
            _spotapi_hash_cache["expires"] = time.time() + _SPOTAPI_HASH_TTL

    get_sha256_hash._otofetch = True  # type: ignore[attr-defined]
    BaseClient.get_sha256_hash = get_sha256_hash

    original_part_hash = getattr(BaseClient, "part_hash", None)
    if original_part_hash is None or getattr(original_part_hash, "_otofetch", False):
        return

    def part_hash(self, name: str) -> str:
        try:
            return original_part_hash(self, name)
        except (IndexError, ValueError):
            # Spotify deployed a new web player and the cached hashes are
            # stale: drop the cache and fetch fresh ones once
            logger.debug("Spotify query hash for %s not found, refreshing", name)
            with _spotapi_hash_lock:
                if _spotapi_hash_cache["value"] is self.raw_hashes:
                    _spotapi_hash_cache["value"] = None
            original(self)
            with _spotapi_hash_lock:
                _spotapi_hash_cache["value"] = self.raw_hashes
                _spotapi_hash_cache["expires"] = time.time() + _SPOTAPI_HASH_TTL
            return original_part_hash(self, name)

    part_hash._otofetch = True  # type: ignore[attr-defined]
    BaseClient.part_hash = part_hash


def _init_free_spotify_client(**kwargs) -> Any:
    """
    Initialize the default SpotipyFree client.
    """

    _cache_spotapi_secret_failures()
    _cache_spotapi_hashes()
    return FreeSpotify(**kwargs)


class SpotifyClient:
    """
    Runtime-selected Spotify client facade.
    """

    _instance: Optional[Any] = None
    _use_official_api = False

    def __new__(cls):
        """
        Return the initialized Spotify client implementation.
        """

        if cls._instance is None:
            raise SpotifyError(
                "Spotify client not created. Call SpotifyClient.init"
                "("
                "client_id, client_secret, user_auth=False, no_cache=False, "
                "headless=False, max_retries=3, use_cache_file=False, "
                "use_official_api=False, auth_token=None, cache_path=None"
                ") first."
            )

        return cls._instance

    def __getattr__(self, name: str) -> Any:
        """
        The selected backend provides Spotify API methods at runtime.
        """

        raise AttributeError(name)

    @classmethod
    def is_using_official_api(cls) -> bool:
        """
        Returns whether the active client uses the official Spotify Web API.
        """

        return cls._use_official_api

    @classmethod
    def init(
        cls,
        client_id: str,
        client_secret: str,
        user_auth: bool = False,
        no_cache: bool = False,
        headless: bool = False,
        max_retries: int = 3,
        use_cache_file: bool = False,
        use_official_api: bool = False,
        auth_token: Optional[str] = None,
        cache_path: Optional[str] = None,
    ) -> Any:
        """
        Initializes the selected SpotifyClient implementation.
        """

        if cls._instance is not None:
            raise SpotifyError("A spotify client has already been initialized")

        kwargs = {
            "client_id": client_id,
            "client_secret": client_secret,
            "user_auth": user_auth,
            "no_cache": no_cache,
            "headless": headless,
            "max_retries": max_retries,
            "use_cache_file": use_cache_file,
            "auth_token": auth_token,
            "cache_path": cache_path,
        }

        official_only_options = [
            option for key, option in OFFICIAL_API_ONLY_OPTIONS.items() if kwargs[key]
        ]
        if official_only_options and not use_official_api:
            logger.info(
                "Using the official Spotify Web API because %s %s requested.",
                ", ".join(official_only_options),
                "was" if len(official_only_options) == 1 else "were",
            )
            use_official_api = True

        if use_official_api:
            cls._instance = _init_official_spotify_client(**kwargs)
        else:
            cls._instance = _init_free_spotify_client(**kwargs)

        cls._use_official_api = use_official_api

        return cls._instance


def save_spotify_cache(cache: Dict[str, Optional[Dict]]):
    """
    Saves the Spotify cache to a file when the official API client is active.

    ### Arguments
    - cache: The cache to save.
    """

    if not SpotifyClient.is_using_official_api():
        return

    cache_file_loc = get_spotify_cache_path()

    logger.debug("Saving Spotify cache to %s", cache_file_loc)

    cache = {
        key: value
        for key, value in cache.items()
        if value is not None and "tracks/" in key
    }

    with open(cache_file_loc, "w", encoding="utf-8") as cache_file:
        json.dump(cache, cache_file)
