"""
Regression tests for provider configuration (no network).
"""

from otofetch.providers.audio.ytmusic import YouTubeMusic


def test_ytmusic_client_uses_english():
    # With language="de" ytmusicapi's "songs" filter returns no results,
    # so only fan-uploaded videos could ever be matched
    client = YouTubeMusic._create_client()  # pylint: disable=protected-access
    assert client.language == "en"
