"""
Shared test helpers: builders for Song and Result objects.
"""

import itertools
from typing import Optional, Sequence

import pytest

from otofetch.types.result import Result
from otofetch.types.song import Song

_ids = itertools.count()


def make_song(
    name: str,
    artists: Sequence[str],
    duration: int = 200,
    album_name: str = "Some Album",
    isrc: Optional[str] = None,
    explicit: bool = False,
) -> Song:
    """Build a Song with sensible defaults for the fields matching ignores."""

    artists = list(artists)
    return Song(
        name=name,
        artists=artists,
        artist=artists[0],
        genres=[],
        disc_number=1,
        disc_count=1,
        album_name=album_name,
        album_artist=artists[0],
        duration=duration,
        year=2020,
        date="2020-01-01",
        track_number=1,
        tracks_count=10,
        song_id="song",
        explicit=explicit,
        publisher="",
        url="https://open.spotify.com/track/song",
        isrc=isrc,
        cover_url=None,
        copyright_text=None,
    )


def make_result(
    name: str,
    author: str = "",
    duration: float = 200,
    artists: Optional[Sequence[str]] = None,
    verified: bool = False,
    views: Optional[int] = None,
    album: Optional[str] = None,
    source: str = "youtube",
    isrc_search: bool = False,
) -> Result:
    """Build a Result with a unique id/url."""

    idx = next(_ids)
    return Result(
        source=source,
        url=f"https://example.com/{idx}",
        verified=verified,
        name=name,
        duration=duration,
        author=author,
        result_id=str(idx),
        isrc_search=isrc_search,
        artists=tuple(artists) if artists else None,
        views=views,
        album=album,
    )


@pytest.fixture(name="song")
def fixture_song() -> Song:
    """A typical single-artist song."""

    return make_song("Blinding Lights", ["The Weeknd"], duration=200, album_name="After Hours")
