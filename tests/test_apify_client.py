"""Unit tests for lib.apify_client normalizers, tier sizing, and read methods."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from lib.apify_client import (
    ApifyClient,
    HASHTAG_COUNT_ACTOR,
    HIGHLIGHTS_ACTOR,
    POSTS_ACTOR,
    TRANSCRIPT_ACTOR,
    _hashtag_count,
    _hashtag_tier,
    _highlight,
    _profile_post,
    _transcript,
)


def _make_client() -> ApifyClient:
    # Build the placeholder value from parts so secret scanners do not flag it.
    placeholder = "_".join(["unit", "apify", "placeholder"])
    return ApifyClient(token=placeholder)


class TestApifyNormalizers(unittest.TestCase):
    def test_hashtag_tier_boundaries(self):
        self.assertIsNone(_hashtag_tier(None))
        self.assertEqual(_hashtag_tier(0), "niche")
        self.assertEqual(_hashtag_tier(49_999), "niche")
        self.assertEqual(_hashtag_tier(50_000), "mid")
        self.assertEqual(_hashtag_tier(500_000), "mid")
        self.assertEqual(_hashtag_tier(500_001), "broad")

    def test_hashtag_count_normalizer_handles_negative_and_missing(self):
        row = _hashtag_count({"hashtag": "#coffee", "hashtag_post_count": 42_000})
        self.assertEqual(row, {"hashtag": "coffee", "post_count": 42_000, "tier": "niche"})
        hidden = _hashtag_count({"hashtag_post_count": -1}, hashtag="#coffee")
        self.assertEqual(hidden, {"hashtag": "coffee", "post_count": None, "tier": None})

    def test_profile_post_normalizer_hidden_counts_and_pin(self):
        row = _profile_post({
            "id": "123",
            "shortcode": "AbC123",
            "caption": "hello",
            "like_count": -1,
            "comment_count": 4,
            "owner_username": "creator",
            "post_type": "REEL",
            "timestamp": "2026-12-15T21:25:14.000Z",
            "is_pinned": True,
        })
        self.assertIsNone(row["likes"])
        self.assertEqual(row["comments"], 4)
        self.assertTrue(row["is_pinned"])
        self.assertEqual(row["url"], "https://www.instagram.com/p/AbC123/")

    def test_transcript_normalizer(self):
        row = _transcript({
            "shortcode": "DZpQwxqimz2",
            "url": "https://www.instagram.com/reel/DZpQwxqimz2/",
            "transcript": "First sentence. Second sentence.",
            "hook": "First sentence.",
            "durationSeconds": 45.5,
            "status": "ok",
        })
        self.assertEqual(row["hook"], "First sentence.")
        self.assertEqual(row["duration_seconds"], 45.5)
        self.assertEqual(row["status"], "ok")

    def test_transcript_normalizer_keeps_non_ok_status(self):
        row = _transcript({"shortcode": "abc", "transcript": None, "hook": None, "status": "too_long"})
        self.assertEqual(row["transcript"], "")
        self.assertEqual(row["hook"], "")
        self.assertEqual(row["status"], "too_long")

    def test_highlight_normalizer_falls_back_to_cover_thumbnail(self):
        row = _highlight({
            "highlightId": "18418674406093901",
            "highlightTitle": "Start Here",
            "highlightUrl": "https://www.instagram.com/stories/highlights/18418674406093901/",
            "coverThumbnailUrl": "https://cdn.example/thumb.jpg",
            "ownerUsername": "nasa",
        })
        self.assertEqual(row["title"], "Start Here")
        self.assertEqual(row["cover_url"], "https://cdn.example/thumb.jpg")


class TestApifyClientMethods(unittest.TestCase):
    def test_fetch_hashtag_count_uses_top_feed_and_caches(self):
        client = _make_client()
        with patch.object(client, "_run", return_value=[{"hashtag": "indiehacker", "hashtag_post_count": 120_000}]) as mock_run:
            first = client.fetch_hashtag_count("#indiehacker")
            second = client.fetch_hashtag_count("indiehacker")
        self.assertEqual(first, {"hashtag": "indiehacker", "post_count": 120_000, "tier": "mid"})
        self.assertEqual(second, first)
        mock_run.assert_called_once_with(HASHTAG_COUNT_ACTOR, {
            "hashtags": ["indiehacker"],
            "feed": "top",
            "maxPostsPerHashtag": 1,
        })

    def test_fetch_post_by_url(self):
        client = _make_client()
        url = "https://www.instagram.com/p/Dg-_RCzlxNU/"
        with patch.object(client, "_run", return_value=[{"id": "1", "shortcode": "Dg-_RCzlxNU", "caption": "hi", "like_count": 10, "comment_count": 2}]) as mock_run:
            post = client.fetch_post(url)
        self.assertIsNotNone(post)
        self.assertEqual(post["caption"], "hi")
        mock_run.assert_called_once_with(POSTS_ACTOR, {
            "directPostUrls": [url],
            "maxPostsPerTarget": 1,
        })

    def test_fetch_profile_posts_strips_at_sign(self):
        client = _make_client()
        with patch.object(client, "_run", return_value=[{"id": "1", "shortcode": "abc", "is_pinned": True}]) as mock_run:
            posts = client.fetch_profile_posts("@natgeo", max_items=9)
        self.assertEqual(len(posts), 1)
        self.assertTrue(posts[0]["is_pinned"])
        mock_run.assert_called_once_with(POSTS_ACTOR, {
            "instagramUsernames": ["natgeo"],
            "maxPostsPerTarget": 9,
        })

    def test_fetch_reel_transcript(self):
        client = _make_client()
        url = "https://www.instagram.com/reel/DZpQwxqimz2/"
        with patch.object(client, "_run", return_value=[{"shortcode": "DZpQwxqimz2", "url": url, "hook": "Stop doing this.", "transcript": "Stop doing this. Here is why.", "status": "ok"}]) as mock_run:
            item = client.fetch_reel_transcript(url)
        self.assertIsNotNone(item)
        self.assertEqual(item["hook"], "Stop doing this.")
        mock_run.assert_called_once_with(TRANSCRIPT_ACTOR, {
            "instagramUrls": [url],
            "maxTranscripts": 1,
            "skipAlreadyDelivered": False,
        })

    def test_fetch_highlights_list_only_mode(self):
        client = _make_client()
        with patch.object(client, "_run", return_value=[{"highlightId": "99", "highlightTitle": "FAQ", "ownerUsername": "natgeo"}]) as mock_run:
            items = client.fetch_highlights("@natgeo", max_items=12)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "FAQ")
        mock_run.assert_called_once_with(HIGHLIGHTS_ACTOR, {
            "usernames": ["natgeo"],
            "includeHighlights": True,
            "includeStories": False,
            "maxHighlightsPerUser": 12,
        })


if __name__ == "__main__":
    unittest.main()
