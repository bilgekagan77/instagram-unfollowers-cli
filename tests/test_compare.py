"""Unit tests for Instagram username parsing, comparison, and report formatting."""

from ig_unfollowers.cli import format_report
from ig_unfollowers.compare import compare_follow_lists, extract_username_from_href, normalize_username


def test_normalize_username_handles_prefixes_and_case() -> None:
    assert normalize_username("  @Alice.Dev/ ") == "alice.dev"
    assert normalize_username("bob_123") == "bob_123"


def test_normalize_username_rejects_invalid_and_reserved() -> None:
    assert normalize_username("") is None
    assert normalize_username("explore") is None
    assert normalize_username("/reels/") is None
    assert normalize_username("bad user!") is None
    assert normalize_username("a" * 31) is None


def test_extract_username_from_href() -> None:
    assert extract_username_from_href("https://www.instagram.com/alice/") == "alice"
    assert extract_username_from_href("/bob.smith/?hl=en") == "bob.smith"
    assert extract_username_from_href("https://www.instagram.com/alice/followers/") is None
    assert extract_username_from_href("https://www.instagram.com/p/C12345/") is None
    assert extract_username_from_href("https://www.instagram.com/explore/") is None
    assert extract_username_from_href("https://example.com/alice/") is None
    assert extract_username_from_href("javascript:void(0)") is None


def test_compare_follow_lists_computes_non_followers() -> None:
    result = compare_follow_lists(
        followers=["alice", "@Bob", "carol", "bob"],
        following=["Alice", "dave", "carol", "eve"],
    )

    assert result.followers == ["alice", "bob", "carol"]
    assert result.following == ["alice", "carol", "dave", "eve"]
    assert result.not_following_back == ["dave", "eve"]
    assert result.mutuals == ["alice", "carol"]
    assert result.fans == ["bob"]


def test_format_report_outputs_non_followers_fans_and_empty_state() -> None:
    non_empty = compare_follow_lists(
        followers=["alice", "bob"],
        following=["alice", "charlie"],
    )
    report = format_report("me", non_empty)
    assert "@charlie" in report
    assert "@bob" in report
    assert "Not following you back: 1" in report
    assert "You don't follow back : 1" in report

    all_mutual = compare_follow_lists(followers=["alice"], following=["alice"])
    empty_report = format_report("me", all_mutual)
    assert "Everyone you follow follows you back!" in empty_report
    assert "You follow back everyone who follows you!" in empty_report
