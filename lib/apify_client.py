"""Apify read client for the Instagram Skills project.

The read layer: given a niche hashtag, a username, or a post/Reel URL, pull the
posts that are traveling in a niche, a profile's public stats, recent grid posts
and highlights, a hashtag's total post count, or a single post's caption and
Reel transcript so a skill can see real numbers instead of guessing. Uses the
run-sync-get-dataset-items endpoint (one HTTP request, no polling).

Auth: APIFY_TOKEN env var (or constructor arg). Get one at
https://console.apify.com/account/integrations (free tier included).

Actors (verified live 2026-07-13):
  - apify/instagram-hashtag-scraper. Input {"hashtags":["marketing"],
    "resultsLimit":20}. Returns posts with caption, likesCount, commentsCount,
    ownerUsername, url. Niche discovery: what is traveling under a hashtag.
  - apify/instagram-profile-scraper. Input {"usernames":["natgeo"]}. Returns
    username, followersCount, postsCount, biography, etc. Competitor/self
    profile stats.

Extra reads, paid per use (input schemas checked 2026-12-29, prices in
references/mcp-read-layer.md):
  - khadinakbar/instagram-hashtag-scraper. Input {"hashtags":["marketing"],
    "feed":"top", "maxPostsPerHashtag":1}. Returns hashtag_post_count for
    niche/mid/broad tier sizing.
  - khadinakbar/instagram-posts-scraper. Input {"directPostUrls":[url],
    "maxPostsPerTarget":1} or {"instagramUsernames":[u],
    "maxPostsPerTarget":9}. Single post-by-URL read or profile grid + pinned
    posts.
  - khadinakbar/instagram-transcript-scraper. Input {"instagramUrls":[url],
    "maxTranscripts":1, "skipAlreadyDelivered":False}. Spoken transcript and
    first-3-seconds hook for a Reel.
  - khadinakbar/instagram-highlights-scraper. Input {"usernames":[u],
    "includeHighlights":True, "includeStories":False,
    "maxHighlightsPerUser":12}. Profile highlight names, order, and covers.

What Instagram does NOT expose reliably: the list of who LIKED a post, or the
identities of the commenters on someone else's post (capped and cookie-gated).
So the read layer is NICHE DISCOVERY + PROFILE/POST/REEL reads, NOT engager
segmentation. That is a platform wall, not a client limitation.

Caching: in-process LRU (256 entries, 6h TTL). force_refresh=True to bypass.
Retries transient 429/5xx (3 attempts, exponential backoff + jitter).
"""
from __future__ import annotations
import os
import random
import time
from collections import OrderedDict
from typing import Any, Optional

import requests
from ._env import load_env

HASHTAG_ACTOR = "apify~instagram-hashtag-scraper"
PROFILE_ACTOR = "apify~instagram-profile-scraper"
HASHTAG_COUNT_ACTOR = "khadinakbar~instagram-hashtag-scraper"
POSTS_ACTOR = "khadinakbar~instagram-posts-scraper"
TRANSCRIPT_ACTOR = "khadinakbar~instagram-transcript-scraper"
HIGHLIGHTS_ACTOR = "khadinakbar~instagram-highlights-scraper"
RUN_SYNC = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
CACHE_MAX_ENTRIES = 256
CACHE_TTL_SECONDS = 6 * 60 * 60
SIGNUP_URL = "https://console.apify.com/account/integrations"


class ApifyError(RuntimeError):
    pass


class ApifyAuthError(ApifyError):
    """No token configured. Message explains the free path + paste fallback."""


def _retry(attempts: int = 3, base_delay: float = 0.6):
    def decorator(fn):
        def wrapper(*args, **kwargs):
            last: Optional[Exception] = None
            for i in range(attempts):
                try:
                    return fn(*args, **kwargs)
                except ApifyError as e:
                    if getattr(e, "status", None) not in RETRYABLE_STATUSES or i == attempts - 1:
                        raise
                    last = e
                    time.sleep(base_delay * (2 ** i) + random.uniform(0, 0.3))
            if last:
                raise last
        return wrapper
    return decorator


def _count(value: Any) -> Optional[int]:
    """A count, or None when the actor says it is hidden (a negative)."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _hashtag_tier(post_count: Optional[int]) -> Optional[str]:
    """Map a hashtag post count onto the 2026 sizing tiers."""
    if post_count is None:
        return None
    if post_count < 50_000:
        return "niche"
    if post_count <= 500_000:
        return "mid"
    return "broad"


def _post(p: dict) -> dict:
    owner = p.get("ownerUsername") or p.get("owner", {}).get("username")
    shortcode = p.get("shortCode") or p.get("shortcode")
    return {
        "id": p.get("id") or shortcode,
        "caption": p.get("caption") or "",
        # The actor returns -1 when a count is hidden by the account. Passing
        # that through as a number ranks a hidden post below a post with zero
        # engagement, so it becomes None: unknown, not worst.
        "likes": _count(p.get("likesCount")),
        "comments": _count(p.get("commentsCount")),
        "owner": owner,
        "type": p.get("type") or p.get("productType"),
        "timestamp": p.get("timestamp"),
        "url": p.get("url") or (f"https://www.instagram.com/p/{shortcode}/" if shortcode else None),
    }


def _profile(p: dict) -> dict:
    return {
        "username": p.get("username"),
        "full_name": p.get("fullName"),
        "followers": p.get("followersCount"),
        "following": p.get("followsCount"),
        "posts": p.get("postsCount"),
        "bio": p.get("biography") or "",
        "verified": p.get("verified", False),
        "is_business": p.get("isBusinessAccount", False),
        "category": p.get("businessCategoryName") or p.get("categoryName"),
        "external_url": p.get("externalUrl"),
        "url": f"https://www.instagram.com/{p.get('username')}/" if p.get("username") else None,
    }


def _hashtag_count(p: dict, hashtag: str = "") -> dict:
    tag = (p.get("hashtag") or hashtag).lstrip("#")
    post_count = _count(p.get("hashtag_post_count"))
    return {
        "hashtag": tag or None,
        "post_count": post_count,
        "tier": _hashtag_tier(post_count),
    }


def _profile_post(p: dict) -> dict:
    shortcode = p.get("shortcode") or p.get("shortCode")
    return {
        "id": p.get("id") or shortcode,
        "caption": p.get("caption") or "",
        "likes": _count(p.get("like_count")),
        "comments": _count(p.get("comment_count")),
        "owner": p.get("owner_username"),
        "type": p.get("post_type"),
        "timestamp": p.get("timestamp"),
        "url": p.get("url") or (f"https://www.instagram.com/p/{shortcode}/" if shortcode else None),
        "is_pinned": bool(p.get("is_pinned", False)),
    }


def _transcript(p: dict) -> dict:
    duration = p.get("durationSeconds")
    return {
        "shortcode": p.get("shortcode"),
        "url": p.get("url"),
        "transcript": p.get("transcript") or "",
        "hook": p.get("hook") or "",
        "duration_seconds": duration if isinstance(duration, (int, float)) and not isinstance(duration, bool) else None,
        "status": p.get("status"),
    }


def _highlight(p: dict) -> dict:
    return {
        "id": p.get("highlightId"),
        "title": p.get("highlightTitle") or "",
        "url": p.get("highlightUrl"),
        "cover_url": p.get("coverImageUrl") or p.get("coverThumbnailUrl"),
        "owner": p.get("ownerUsername"),
    }


class ApifyClient:
    def __init__(self, token: Optional[str] = None, timeout: int = 180):
        load_env()
        self.token = token or os.environ.get("APIFY_TOKEN")
        self.timeout = timeout
        self._cache: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()

    def _require(self) -> str:
        if not self.token:
            raise ApifyAuthError(
                "No APIFY_TOKEN set. Get one free at "
                f"{SIGNUP_URL}. Or paste the posts/profile stats you already have "
                "and the skill will run the same analysis on them."
            )
        return self.token

    def _cget(self, k):
        h = self._cache.get(k)
        if h and (time.time() - h[0]) < CACHE_TTL_SECONDS:
            self._cache.move_to_end(k)
            return h[1]
        return None

    def _cput(self, k, v):
        self._cache[k] = (time.time(), v)
        self._cache.move_to_end(k)
        while len(self._cache) > CACHE_MAX_ENTRIES:
            self._cache.popitem(last=False)

    @_retry()
    def _run(self, actor: str, payload: dict) -> list[dict]:
        try:
            r = requests.post(RUN_SYNC.format(actor=actor),
                              params={"token": self._require()}, json=payload,
                              allow_redirects=False, timeout=self.timeout)
        except requests.RequestException as e:
            err = ApifyError(f"network error: {e}"); err.status = 503; raise err
        if r.status_code >= 400:
            err = ApifyError(f"actor returned {r.status_code}: {r.text[:200]}")
            err.status = r.status_code; raise err
        data = r.json()
        if not isinstance(data, list):
            raise ApifyError(f"unexpected response shape: {str(data)[:150]}")
        if data and isinstance(data[0], dict) and data[0].get("error"):
            raise ApifyError(f"actor error: {data[0].get('errorDescription') or data[0].get('error')}")
        return data

    # ---- public read methods ----
    RESULT_TYPES = ("reels", "posts", "stories")

    def fetch_niche_posts(self, hashtag: str, max_items: int = 20,
                          kind: str = "reels",
                          force_refresh: bool = False) -> list[dict]:
        """What is traveling under a hashtag. Returns caption, likes, comments,
        owner, url per item.

        `kind` reaches the actor as `resultsType` and defaults to reels, which
        is the only mode that carries engagement. The actor's own default,
        "posts", returns the most recent feed posts, and those are minutes old:
        measured across #marketing, #fitness and #coffee, 14 of 15 rows came
        back with `likesCount` of 0, while reels on the same hashtags returned
        758, 2004, 3462 and so on. Ranking "what is working" over the posts mode
        was ranking noise. Pass kind="posts" when the question really is what
        was just published.
        """
        if kind not in self.RESULT_TYPES:
            raise ValueError(f"kind must be one of {self.RESULT_TYPES}, got {kind!r}")
        h = hashtag.lstrip("#")
        ck = f"hashtag:{h}:{max_items}:{kind}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(HASHTAG_ACTOR, {"hashtags": [h], "resultsLimit": max_items,
                                         "resultsType": kind})
        out = [_post(p) for p in rows if isinstance(p, dict) and (p.get("id") or p.get("shortCode"))]
        self._cput(ck, out)
        return out

    def fetch_profile(self, username: str,
                      force_refresh: bool = False) -> Optional[dict]:
        """Public profile stats for a handle (self or competitor).
        Returns username, followers, posts, bio, and more."""
        u = username.lstrip("@")
        ck = f"profile:{u}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(PROFILE_ACTOR, {"usernames": [u]})
        prof = next((_profile(p) for p in rows
                     if isinstance(p, dict) and p.get("username")), None)
        self._cput(ck, prof)
        return prof

    def fetch_hashtag_count(self, hashtag: str,
                            force_refresh: bool = False) -> Optional[dict]:
        """Total post count and 2026 sizing tier (niche/mid/broad) for a hashtag."""
        h = hashtag.lstrip("#").strip()
        ck = f"hashtag_count:{h}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(HASHTAG_COUNT_ACTOR, {
            "hashtags": [h],
            "feed": "top",
            "maxPostsPerHashtag": 1,
        })
        item = next((_hashtag_count(p, h) for p in rows
                     if isinstance(p, dict) and _count(p.get("hashtag_post_count")) is not None), None)
        self._cput(ck, item)
        return item

    def fetch_post(self, url: str,
                   force_refresh: bool = False) -> Optional[dict]:
        """Public post or Reel metadata and caption by direct URL."""
        target = url.strip()
        ck = f"post:{target}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(POSTS_ACTOR, {
            "directPostUrls": [target],
            "maxPostsPerTarget": 1,
        })
        post = next((_profile_post(p) for p in rows
                     if isinstance(p, dict) and (p.get("id") or p.get("shortcode"))), None)
        self._cput(ck, post)
        return post

    def fetch_profile_posts(self, username: str, max_items: int = 9,
                            force_refresh: bool = False) -> list[dict]:
        """Recent public posts for a handle (first-9 grid, pinned posts, cadence)."""
        u = username.lstrip("@").strip()
        ck = f"profile_posts:{u}:{max_items}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(POSTS_ACTOR, {
            "instagramUsernames": [u],
            "maxPostsPerTarget": max_items,
        })
        out = [_profile_post(p) for p in rows
               if isinstance(p, dict) and (p.get("id") or p.get("shortcode"))]
        self._cput(ck, out)
        return out

    def fetch_reel_transcript(self, url: str,
                              force_refresh: bool = False) -> Optional[dict]:
        """Spoken transcript and first-3-seconds hook for a public Reel URL.

        Use the text only when `status` is "ok". `skipAlreadyDelivered` is sent
        as False because the actor defaults it to True and then returns no row
        for a Reel this account has read before.
        """
        target = url.strip()
        ck = f"transcript:{target}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(TRANSCRIPT_ACTOR, {
            "instagramUrls": [target],
            "maxTranscripts": 1,
            "skipAlreadyDelivered": False,
        })
        item = next((_transcript(p) for p in rows
                     if isinstance(p, dict) and (p.get("shortcode") or p.get("url"))), None)
        self._cput(ck, item)
        return item

    def fetch_highlights(self, username: str, max_items: int = 12,
                         force_refresh: bool = False) -> list[dict]:
        """Public story highlights list (titles, order, cover URLs) for a handle."""
        u = username.lstrip("@").strip()
        ck = f"highlights:{u}:{max_items}"
        if not force_refresh and (c := self._cget(ck)) is not None:
            return c
        rows = self._run(HIGHLIGHTS_ACTOR, {
            "usernames": [u],
            "includeHighlights": True,
            "includeStories": False,
            "maxHighlightsPerUser": max_items,
        })
        out = [_highlight(p) for p in rows
               if isinstance(p, dict) and (p.get("highlightId") or p.get("highlightTitle"))]
        self._cput(ck, out)
        return out


if __name__ == "__main__":
    import json as _json
    print(_json.dumps(ApifyClient().fetch_profile("natgeo"), indent=2))
    print(_json.dumps(ApifyClient().fetch_niche_posts("marketing", 2), indent=2))
