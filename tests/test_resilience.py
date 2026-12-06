"""
Failure scenarios: nothing optional (lyrics, one bad link, stale caches)
may stop a run. No network.
"""

import pytest

from otofetch.download.downloader import Downloader
from otofetch.types.song import Song
from otofetch.utils import search as search_module

from conftest import make_song


# --- one bad link in the query --------------------------------------------


@pytest.fixture(name="no_retry_delay")
def fixture_no_retry_delay(monkeypatch):
    monkeypatch.setattr(search_module, "QUERY_RETRY_DELAY", 0)


def test_bad_link_skipped_others_processed(monkeypatch, no_retry_delay):
    good = make_song("Good", ["Artist"])

    def from_url(url):
        if "bad" in url:
            raise RuntimeError("Spotify said no")
        return good

    monkeypatch.setattr(Song, "from_url", staticmethod(from_url))

    songs = search_module.get_simple_songs(
        [
            "https://open.spotify.com/track/bad",
            "https://open.spotify.com/track/good",
        ]
    )

    assert songs == [good]


def test_transient_failure_retried(monkeypatch, no_retry_delay):
    good = make_song("Good", ["Artist"])
    calls = []

    def from_url(url):
        calls.append(url)
        if len(calls) == 1:
            raise ConnectionError("temporary")
        return good

    monkeypatch.setattr(Song, "from_url", staticmethod(from_url))

    assert search_module.get_simple_songs(["https://open.spotify.com/track/x"]) == [good]
    assert len(calls) == 2


def test_permanent_failure_gives_up(monkeypatch, no_retry_delay):
    calls = []

    def from_url(url):
        calls.append(url)
        raise RuntimeError("down")

    monkeypatch.setattr(Song, "from_url", staticmethod(from_url))

    assert search_module.get_simple_songs(["https://open.spotify.com/track/x"]) == []
    assert len(calls) == search_module.QUERY_ATTEMPTS


# --- lyrics ----------------------------------------------------------------


class Lyrics:
    def __init__(self, name, result=None, error=None):
        self.name = name
        self.result = result
        self.error = error

    def get_lyrics(self, name, artists):
        if self.error:
            raise self.error
        return self.result


def lyrics_downloader(providers):
    downloader = object.__new__(Downloader)
    downloader.lyrics_providers = providers
    return downloader


def test_broken_lyrics_provider_falls_through():
    downloader = lyrics_downloader(
        [Lyrics("broken", error=ConnectionError("boom")), Lyrics("ok", "la la")]
    )
    assert downloader.search_lyrics(make_song("S", ["A"])) == "la la"


def test_no_lyrics_anywhere_returns_none():
    downloader = lyrics_downloader(
        [Lyrics("a", error=TimeoutError()), Lyrics("b", None)]
    )
    assert downloader.search_lyrics(make_song("S", ["A"])) is None


# --- stale Spotify query hashes --------------------------------------------


def test_stale_spotify_hashes_refreshed(monkeypatch):
    spotapi_client = pytest.importorskip("spotapi.client")
    from otofetch.utils import spotify  # pylint: disable=import-outside-toplevel

    base_client = spotapi_client.BaseClient
    versions = iter(['old "x","query","1"', 'new "track","query","abc"'])
    fetches = []

    def fetch(self):
        fetches.append(1)
        self.raw_hashes = next(versions)

    def part_hash(self, name):
        if self.raw_hashes is spotapi_client._Undefined:  # pylint: disable=protected-access
            self.get_sha256_hash()
        return str(self.raw_hashes).split(f'"{name}","query","')[1].split('"')[0]

    monkeypatch.setattr(base_client, "get_sha256_hash", fetch)
    monkeypatch.setattr(base_client, "part_hash", part_hash)
    monkeypatch.setitem(spotify._spotapi_hash_cache, "value", None)  # pylint: disable=protected-access
    monkeypatch.setitem(spotify._spotapi_hash_cache, "expires", 0.0)  # pylint: disable=protected-access

    spotify._cache_spotapi_hashes()  # pylint: disable=protected-access

    client = object.__new__(base_client)
    client.raw_hashes = spotapi_client._Undefined  # pylint: disable=protected-access

    # first fetch is stale (no "track" hash) -> refreshed automatically
    assert client.part_hash("track") == "abc"
    assert len(fetches) == 2

    # the fresh hashes are shared with the next client
    other = object.__new__(base_client)
    other.raw_hashes = spotapi_client._Undefined  # pylint: disable=protected-access
    assert other.part_hash("track") == "abc"
    assert len(fetches) == 2
