"""Pure helper functions for parsing Instagram usernames and comparing follow lists."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urlparse

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._]{1,30}$")

# Top-level Instagram routes that are not user profile pages.
RESERVED_ROUTES = frozenset(
    {
        "about",
        "accounts",
        "activity",
        "api",
        "challenge",
        "developer",
        "direct",
        "directory",
        "emails",
        "explore",
        "graphql",
        "help",
        "legal",
        "lite",
        "nametag",
        "notifications",
        "oauth",
        "p",
        "press",
        "privacy",
        "reel",
        "reels",
        "safety",
        "settings",
        "static",
        "stories",
        "tv",
        "web",
        "your_activity",
    }
)


@dataclass(frozen=True)
class FollowComparison:
    """Result of comparing Instagram followers against following."""

    followers: list[str]
    following: list[str]
    not_following_back: list[str]
    mutuals: list[str]
    fans: list[str]


def normalize_username(username: str) -> str | None:
    """Return a canonical lowercase username, or None if invalid."""
    cleaned = username.strip().lstrip("@").strip("/").lower()
    if not cleaned or cleaned in RESERVED_ROUTES:
        return None
    if not USERNAME_PATTERN.fullmatch(cleaned):
        return None
    return cleaned


def extract_username_from_href(href: str) -> str | None:
    """Extract an Instagram username from an anchor href, ignoring non-profile links."""
    if not href:
        return None

    parsed = urlparse(href.strip())
    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        return None
    if parsed.netloc:
        host = parsed.netloc.lower().split(":", 1)[0]
        if host != "instagram.com" and not host.endswith(".instagram.com"):
            return None

    parts = [segment for segment in parsed.path.split("/") if segment]
    if len(parts) != 1:
        return None

    return normalize_username(parts[0])


def _normalize_collection(usernames: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in usernames:
        normalized = normalize_username(raw)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return sorted(result)


def compare_follow_lists(
    followers: Iterable[str],
    following: Iterable[str],
) -> FollowComparison:
    """Compare followers and following iterables and compute set differences."""
    norm_followers = _normalize_collection(followers)
    norm_following = _normalize_collection(following)

    followers_set = set(norm_followers)
    following_set = set(norm_following)

    return FollowComparison(
        followers=norm_followers,
        following=norm_following,
        not_following_back=sorted(following_set - followers_set),
        mutuals=sorted(following_set & followers_set),
        fans=sorted(followers_set - following_set),
    )
