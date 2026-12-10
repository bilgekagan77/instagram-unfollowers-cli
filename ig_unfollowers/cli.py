"""Command-line interface for finding Instagram accounts that do not follow back."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from .compare import FollowComparison, compare_follow_lists, normalize_username
from .scraper import (
    DEFAULT_ACCEPT_LANGUAGE,
    ListKind,
    create_chrome_driver,
    detect_logged_in_username,
    fetch_follow_lists,
    open_login_page,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="ig-unfollowers",
        description=(
            "Open Chrome with Selenium, let you sign in to Instagram, collect your "
            "followers and following lists, and print accounts you follow that do "
            "not follow you back."
        ),
    )
    parser.add_argument(
        "-u",
        "--username",
        help="Your Instagram username. If omitted, the app tries to auto-detect it after login.",
    )
    parser.add_argument(
        "--scroll-pause",
        type=float,
        default=1.1,
        help="Base delay in seconds between modal scroll steps (default: 1.1).",
    )
    parser.add_argument(
        "--chrome-profile",
        help="Optional path to a Chrome user-data directory to reuse an existing session.",
    )
    parser.add_argument(
        "--lang",
        default=DEFAULT_ACCEPT_LANGUAGE,
        help=f"Accept-Language header sent by Chrome (default: {DEFAULT_ACCEPT_LANGUAGE!r}).",
    )
    return parser


def _format_account_section(
    title: str,
    accounts: list[str],
    empty_message: str,
) -> list[str]:
    """Format a titled numbered section of Instagram accounts."""
    section = [
        "-" * 60,
        f"{title} ({len(accounts)})",
        "-" * 60,
    ]
    if not accounts:
        section.append(empty_message)
        return section

    for idx, account in enumerate(accounts, start=1):
        section.append(f"{idx:>4}. @{account}  (https://www.instagram.com/{account}/)")
    return section


def format_report(username: str, result: FollowComparison) -> str:
    """Format the comparison summary, non-followers, and fans for terminal output."""
    lines = [
        "",
        "=" * 60,
        f"Instagram Follow Report for @{username}",
        "=" * 60,
        f"Followers             : {len(result.followers)}",
        f"Following             : {len(result.following)}",
        f"Mutuals               : {len(result.mutuals)}",
        f"Not following you back: {len(result.not_following_back)}",
        f"You don't follow back : {len(result.fans)}",
    ]

    lines.extend(
        _format_account_section(
            title="Accounts you follow that don't follow you back",
            accounts=result.not_following_back,
            empty_message="Everyone you follow follows you back!",
        )
    )
    lines.extend(
        _format_account_section(
            title="Accounts that follow you that you don't follow back",
            accounts=result.fans,
            empty_message="You follow back everyone who follows you!",
        )
    )

    lines.append("=" * 60)
    return "\n".join(lines)


def _resolve_username(provided: str | None, detected: str | None) -> str:
    if provided:
        cleaned = normalize_username(provided)
        if not cleaned:
            raise ValueError(f"Invalid Instagram username: {provided!r}")
        return cleaned

    if detected:
        print(f"Detected signed-in account: @{detected}")
        return detected

    while True:
        entered = input("Could not auto-detect username. Enter your Instagram username: ").strip()
        cleaned = normalize_username(entered)
        if cleaned:
            return cleaned
        print("Invalid username format. Please try again.")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Instagram unfollowers CLI workflow."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.scroll_pause <= 0:
        parser.error("--scroll-pause must be greater than 0")

    print("Launching Chrome...")
    driver = create_chrome_driver(
        user_data_dir=args.chrome_profile,
        accept_language=args.lang,
    )

    try:
        open_login_page(driver)
        print("Chrome opened at Instagram.")
        print("1. Sign in to your Instagram account in the Chrome window.")
        print("2. Complete any 2FA / security prompts if shown.")
        input("3. Press ENTER here once you are signed in... ")

        detected = None if args.username else detect_logged_in_username(driver)
        username = _resolve_username(args.username, detected)

        print(f"\nOpening profile @{username} and collecting lists...")

        def report_progress(kind: ListKind, count: int) -> None:
            print(f"  Collecting {kind}: {count} found...", end="\r", flush=True)

        followers, following = fetch_follow_lists(
            driver,
            profile_username=username,
            scroll_pause=args.scroll_pause,
            on_progress=report_progress,
        )
        # Clear any carriage-return progress line cleanly.
        print(" " * 50, end="\r")
        print(f"Collected {len(followers)} followers and {len(following)} following.")

        comparison = compare_follow_lists(followers=followers, following=following)
        print(format_report(username, comparison))
        return 0
    except KeyboardInterrupt:
        print("\nCancelled by user.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    finally:
        driver.quit()


if __name__ == "__main__":
    raise SystemExit(main())
