"""
Tests for AudioProvider.search_candidates with a fake provider (no network).
"""

from typing import Dict, List

import pytest

from otofetch.providers.audio.base import AudioProvider, add_views_bonus

from conftest import make_result, make_song


class FakeProvider(AudioProvider):
    """Provider that returns canned results per query and records queries."""

    SUPPORTS_ISRC = False
    GET_RESULTS_OPTS = [{}]

    def __init__(self, responses: Dict[str, list]):  # pylint: disable=super-init-not-called
        self.responses = responses
        self.queries: List[str] = []
        self.search_query = None
        self.filter_results = True

    def get_results(self, search_term: str, **kwargs):
        self.queries.append(search_term)
        return self.responses.get(search_term, [])


@pytest.fixture(name="song")
def fixture_song():
    return make_song("Blinding Lights (Remix)", ["The Weeknd"], album_name="After Hours")


def test_fallback_queries_skipped_after_good_match(song):
    official = make_result("The Weeknd - Blinding Lights (Remix)", "The Weeknd")
    provider = FakeProvider({"the weeknd - blinding lights (remix)": [official]})

    assert provider.search_candidates(song) == [official.url]
    assert provider.queries == ["the weeknd - blinding lights (remix)"]


def test_fallback_queries_used_when_nothing_found(song):
    official = make_result("The Weeknd - Blinding Lights", "The Weeknd")
    provider = FakeProvider({"blinding lights": [official]})

    assert provider.search_candidates(song) == [official.url]
    # main query, cleaned queries, album query, then title only
    assert provider.queries[0] == "the weeknd - blinding lights (remix)"
    assert provider.queries[-1] == "blinding lights"


def test_covers_never_returned(song):
    cover = make_result("Blinding Lights (Remix) - AI Cover", "AI Voices")
    provider = FakeProvider({"the weeknd - blinding lights (remix)": [cover]})

    assert provider.search_candidates(song) == []


def test_candidates_ordered_and_limited(song):
    results = [
        make_result("The Weeknd - Blinding Lights (Remix)", "The Weeknd"),
        make_result("The Weeknd - Blinding Lights (Remix) [Lyrics]", "Lyrics Channel"),
        make_result("Blinding Lights (Remix)", "Random"),
    ]
    provider = FakeProvider({"the weeknd - blinding lights (remix)": results})

    candidates = provider.search_candidates(song, limit=2)
    assert len(candidates) == 2
    assert candidates[0] == results[0].url


def test_views_break_near_ties():
    song = make_song("Blinding Lights", ["The Weeknd"])
    popular = make_result("The Weeknd - Blinding Lights", "The Weeknd", views=900_000_000)
    obscure = make_result("The Weeknd - Blinding Lights", "The Weeknd", views=1_200)
    provider = FakeProvider({"the weeknd - blinding lights": [obscure, popular]})

    assert provider.search_candidates(song)[0] == popular.url


def test_add_views_bonus_bounds():
    a = make_result("a", views=1_000_000)
    b = make_result("b", views=10)
    c = make_result("c", views=None)

    bonus = add_views_bonus({a: 99.0, b: 50.0, c: 50.0})

    assert bonus[a] == pytest.approx(104.0)  # ranking only, not capped
    assert 50.0 < bonus[b] < 55.0
    assert bonus[c] == 50.0


def test_add_views_bonus_no_views_is_noop():
    a = make_result("a")
    b = make_result("b", views=1)
    assert add_views_bonus({a: 70.0, b: 60.0}) == {a: 70.0, b: 60.0}
