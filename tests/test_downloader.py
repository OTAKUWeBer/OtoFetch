"""
Tests for provider chaining in Downloader.search_candidates, config migration
and the progress tracker (no network).
"""

import pytest

from otofetch.download.downloader import Downloader
from otofetch.download.progress_handler import ProgressTracker
from otofetch.utils.config import DOWNLOADER_OPTIONS, modernize_settings

from conftest import make_song


class FakeProvider:
    """Provider returning canned scored candidates and counting calls."""

    def __init__(self, name, candidates=None, error=None):
        self.name = name
        self.candidates = candidates or []
        self.error = error
        self.calls = 0

    def search_candidates_scored(self, song, only_verified=False, limit=3):
        self.calls += 1
        if self.error:
            raise self.error
        return self.candidates[:limit]


def make_downloader(providers):
    # Skip __init__ (needs ffmpeg, config, network)
    downloader = object.__new__(Downloader)
    downloader.audio_providers = providers
    downloader.settings = {"only_verified_results": False}
    return downloader


def search(providers, song):
    return make_downloader(providers).search_candidates(song)


@pytest.fixture(name="song")
def fixture_song():
    return make_song("Blinding Lights", ["The Weeknd"])


def test_stops_after_good_match(song):
    first = FakeProvider("ytm", [("ytm/1", 95.0), ("ytm/2", 60.0)])
    second = FakeProvider("yt", [("yt/1", 99.0)])

    assert search([first, second], song) == ["ytm/1", "ytm/2"]
    assert second.calls == 0


def test_falls_through_on_weak_match(song):
    first = FakeProvider("ytm", [("ytm/1", 60.0)])
    second = FakeProvider("yt", [("yt/1", 90.0)])
    third = FakeProvider("sc", [("sc/1", 90.0)])

    # everything found so far is ranked together: the strong YouTube match
    # beats the weak YouTube Music one
    assert search([first, second, third], song) == ["yt/1", "ytm/1"]
    assert third.calls == 0


def test_equal_scores_keep_provider_priority(song):
    first = FakeProvider("ytm", [("ytm/1", 70.0)])
    second = FakeProvider("yt", [("yt/1", 70.0)])
    assert search([first, second], song) == ["ytm/1", "yt/1"]


def test_falls_through_on_no_results_or_error(song):
    empty = FakeProvider("ytm", [])
    broken = FakeProvider("yt", error=RuntimeError("boom"))
    last = FakeProvider("sc", [("sc/1", 85.0)])

    assert search([empty, broken, last], song) == ["sc/1"]


def test_duplicates_removed(song):
    first = FakeProvider("a", [("same", 60.0)])
    second = FakeProvider("b", [("same", 90.0), ("other", 85.0)])

    assert search([first, second], song) == ["other", "same"]


def test_no_results_raises(song):
    with pytest.raises(LookupError):
        search([FakeProvider("a", [])], song)


def test_remaining_providers_searched_only_when_needed(song):
    first = FakeProvider("ytm", [("ytm/1", 95.0)])
    second = FakeProvider("yt", [("yt/1", 50.0)])
    third = FakeProvider("sc", [("sc/1", 90.0)])

    batches = make_downloader([first, second, third]).candidate_batches(song)

    assert next(batches) == ["ytm/1"]
    assert (second.calls, third.calls) == (0, 0)

    # caller asks for more (all downloads failed): search continues
    assert next(batches) == ["sc/1", "yt/1"]
    assert (second.calls, third.calls) == (1, 1)
    assert next(batches, None) is None


def test_weak_results_still_returned_when_nothing_good(song):
    first = FakeProvider("ytm", [("ytm/1", 55.0)])
    second = FakeProvider("yt", [("yt/1", 60.0)])
    assert list(make_downloader([first, second]).candidate_batches(song)) == [
        ["yt/1", "ytm/1"]
    ]


# --- config ----------------------------------------------------------------


def test_default_provider_order():
    assert DOWNLOADER_OPTIONS["audio_providers"][0] == "youtube-music"


@pytest.mark.parametrize(
    "old",
    [["youtube-music"], ["youtube", "youtube-music", "soundcloud"]],
)
def test_old_provider_defaults_migrated(old):
    options = {"audio_providers": list(old)}
    modernize_settings(options)  # type: ignore[arg-type]
    assert options["audio_providers"] == ["youtube-music", "youtube", "soundcloud"]


def test_custom_provider_list_kept():
    options = {"audio_providers": ["soundcloud", "youtube"]}
    modernize_settings(options)  # type: ignore[arg-type]
    assert options["audio_providers"] == ["soundcloud", "youtube"]


# --- progress tracker ------------------------------------------------------


def test_progress_trackers_are_independent(song):
    first, second = ProgressTracker(), ProgressTracker()
    first.add(song)
    assert song.url in first.songs
    assert song.url not in second.songs


# --- lyrics ----------------------------------------------------------------


def test_default_lyrics_start_with_synced():
    assert DOWNLOADER_OPTIONS["lyrics_providers"][0] == "synced"


def test_old_lyrics_default_migrated():
    options = {"lyrics_providers": ["genius", "azlyrics", "musixmatch"]}
    modernize_settings(options)  # type: ignore[arg-type]
    assert options["lyrics_providers"] == ["synced", "genius", "musixmatch"]


def test_disabled_lyrics_kept():
    options = {"lyrics_providers": []}
    modernize_settings(options)  # type: ignore[arg-type]
    assert options["lyrics_providers"] == []


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["download", "x"], None),  # not given: config/default decides
        (["download", "x", "--no-lyrics"], []),
        (["download", "x", "--lyrics", "synced", "genius"], ["synced", "genius"]),
    ],
)
def test_lyrics_arguments(argv, expected):
    from otofetch.utils.arguments import create_parser

    assert create_parser().parse_args(argv).lyrics_providers == expected


def test_no_lyrics_overrides_config():
    from argparse import Namespace

    from otofetch.utils.config import create_settings_type

    settings = create_settings_type(
        Namespace(lyrics_providers=[]),
        {"lyrics_providers": ["synced"]},
        DOWNLOADER_OPTIONS,
    )
    assert settings["lyrics_providers"] == []
