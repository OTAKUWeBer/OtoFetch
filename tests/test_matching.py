"""
Tests for otofetch.utils.matching.
"""

import pytest

from otofetch.utils.matching import (
    album_in_result,
    calc_time_match,
    check_forbidden_words,
    order_results,
)

from conftest import make_result, make_song


# --- check_forbidden_words -------------------------------------------------


@pytest.mark.parametrize(
    "title, expected",
    [
        ("SpongeBob sings Blinding Lights (AI Cover)", {"sings", "ai cover"}),
        ("Blinding Lights - Nightcore", {"nightcore"}),
        ("Blinding Lights (sped up)", {"sped up"}),
        ("Blinding Lights (Karaoke Version)", {"karaoke"}),
        ("Blinding Lights 8D Audio", {"8d audio"}),
        ("Blinding Lights but it's 8 bit", {"8 bit"}),
        ("Blinding Lights | Male Version", {"male version"}),
        ("Blinding Lights 1 Hour Loop", {"1 hour"}),
        ("Blinding Lights (Live at Wembley)", {"live"}),
    ],
)
def test_forbidden_words_detected(song, title, expected):
    found, words = check_forbidden_words(song, make_result(title))
    assert found
    assert set(words) == expected


@pytest.mark.parametrize(
    "title",
    [
        "The Weeknd - Blinding Lights (Official Audio)",
        # substrings of forbidden words must not count
        "The Weeknd - Blinding Lights (Deliver Edition)",
        "Discover: The Weeknd - Blinding Lights",
        "Blinding Lights (Coverage Special)",
    ],
)
def test_forbidden_words_whole_words_only(song, title):
    found, words = check_forbidden_words(song, make_result(title))
    assert not found, words


def test_forbidden_word_allowed_when_in_song_name():
    song = make_song("Live Forever", ["Oasis"])
    found, _ = check_forbidden_words(song, make_result("Oasis - Live Forever"))
    assert not found


def test_forbidden_word_allowed_when_in_album_or_artist():
    song = make_song("Song", ["Band"], album_name="Unplugged Live")
    assert not check_forbidden_words(song, make_result("Band - Song (Live)"))[0]

    song = make_song("Song", ["Nightcore Gang"])
    assert not check_forbidden_words(song, make_result("Nightcore Gang - Song"))[0]


def test_ai_alone_is_not_forbidden():
    # "ai" is a common word in Japanese titles ("love")
    song = make_song("Ai no Uta", ["Some Artist"])
    found, _ = check_forbidden_words(song, make_result("Some Artist - Ai no Uta"))
    assert not found


# --- album_in_result -------------------------------------------------------


def test_album_in_result(song):
    assert album_in_result(song, make_result("After Hours - Blinding Lights", "x"))
    assert not album_in_result(song, make_result("Blinding Lights", "x"))


def test_album_in_result_ignores_short_or_same_as_title():
    song = make_song("Blinding Lights", ["The Weeknd"], album_name="Blinding Lights")
    assert not album_in_result(song, make_result("Blinding Lights", "x"))

    song = make_song("Song", ["X"], album_name="EP")
    assert not album_in_result(song, make_result("Song EP", "x"))


# --- calc_time_match -------------------------------------------------------


def test_time_match_tiers(song):
    assert calc_time_match(song, make_result("x", duration=203)) == 100.0
    assert calc_time_match(song, make_result("x", duration=212)) == 85.0
    assert calc_time_match(song, make_result("x", duration=225)) == 65.0
    assert calc_time_match(song, make_result("x", duration=250)) == 40.0
    assert calc_time_match(song, make_result("x", duration=400)) < 25


# --- order_results ---------------------------------------------------------


def best(results):
    return max(results.items(), key=lambda x: x[1])[0]


def test_official_beats_character_cover(song):
    official = make_result("The Weeknd - Blinding Lights (Official Audio)", "The Weeknd")
    cover = make_result("SpongeBob sings Blinding Lights", "MemeVoices")
    ai_cover = make_result("Blinding Lights (AI Cover)", "AI Songs")

    scores = order_results([cover, ai_cover, official], song)

    assert best(scores) is official
    # derivative uploads by non-artists are rejected outright
    assert cover not in scores
    assert ai_cover not in scores


def test_same_title_other_channel_ranks_below_official(song):
    official = make_result("Blinding Lights", "The Weeknd - Topic")
    random_upload = make_result("Blinding Lights", "Some Random Channel")

    scores = order_results([random_upload, official], song)

    assert scores[official] > scores[random_upload]
    # title alone must not be enough to look like a near perfect match
    assert scores[official] - scores[random_upload] >= 10


def test_nightcore_rejected(song):
    nightcore = make_result("Nightcore - Blinding Lights", "NightcoreMix", duration=170)
    assert nightcore not in order_results([nightcore], song)


def test_artist_cover_penalised_not_rejected(song):
    # the artist's own live version is still usable, just ranked lower
    official = make_result("The Weeknd - Blinding Lights", "The Weeknd")
    live = make_result("The Weeknd - Blinding Lights (Live)", "The Weeknd")

    scores = order_results([official, live], song)

    assert live in scores
    assert scores[official] > scores[live]


def test_ost_upload_matched_via_album():
    song = make_song(
        "Vogel im Käfig",
        ["Hiroyuki Sawano"],
        duration=420,
        album_name="Attack on Titan Original Soundtrack",
    )
    ost = make_result(
        "Attack on Titan Original Soundtrack - Vogel im Käfig", "AnimeOST", duration=421
    )
    other = make_result("Vogel im Käfig", "Random Person", duration=421)

    scores = order_results([other, ost], song)

    assert ost in scores
    assert scores[ost] > scores[other]


def test_wrong_duration_rejected(song):
    long_loop = make_result("The Weeknd - Blinding Lights", "The Weeknd", duration=3600)
    assert long_loop not in order_results([long_loop], song)


def test_unrelated_title_rejected(song):
    unrelated = make_result("Save Your Tears", "Someone Else")
    assert unrelated not in order_results([unrelated], song)


def test_multi_artist_song():
    song = make_song("Under Pressure", ["Queen", "David Bowie"], duration=248)
    official = make_result("Queen & David Bowie - Under Pressure", "Queen Official", duration=248)
    cover = make_result("Under Pressure (Cover)", "Garage Band", duration=250)

    scores = order_results([cover, official], song)

    assert best(scores) is official
    assert cover not in scores


def test_verified_result_with_artists():
    song = make_song("Blinding Lights", ["The Weeknd"], album_name="After Hours")
    verified = make_result(
        "Blinding Lights",
        "The Weeknd",
        artists=["The Weeknd"],
        verified=True,
        album="After Hours",
    )
    scores = order_results([verified], song)
    assert scores[verified] >= 90


def test_artist_channel_beats_artist_in_title_only(song):
    # YouTube Music videos: result.artists holds the uploading channel
    by_artist = make_result(
        "The Weeknd - Blinding Lights", "The Weeknd", artists=["The Weeknd"]
    )
    by_fan = make_result(
        "The Weeknd - Blinding Lights", "SweetArtist", artists=["SweetArtist"]
    )

    scores = order_results([by_fan, by_artist], song)

    assert scores[by_artist] > scores[by_fan]


def test_hz_edits_rejected(song):
    edit = make_result("The Weeknd - Blinding Lights (432Hz)", "432Hz VIBEz", artists=["432Hz VIBEz"])
    assert edit not in order_results([edit], song)


def test_single_artist_score_never_exceeds_100(song):
    result = make_result("The Weeknd - Blinding Lights (Live)", "The Weeknd")
    official = make_result("The Weeknd - Blinding Lights", "The Weeknd")
    scores = order_results([result, official], song)
    assert all(0 <= v <= 100 for v in scores.values())
    assert scores[official] > scores[result]
