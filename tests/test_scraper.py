"""Unit tests for scraper header configuration and Turkish/English detection helpers."""

from unittest.mock import MagicMock

from ig_unfollowers import scraper


def test_build_user_agent_and_headers() -> None:
    headers = scraper.build_http_headers(
        accept_language="tr-TR,tr;q=0.9,en-US;q=0.8",
        chrome_version="135.0.7049.42",
    )
    assert "Chrome/135.0.0.0" in headers["User-Agent"]
    assert headers["Accept-Language"] == "tr-TR,tr;q=0.9,en-US;q=0.8"
    assert headers["DNT"] == "1"
    assert '"Google Chrome";v="135"' in headers["Sec-CH-UA"]
    assert headers["Sec-CH-UA-Mobile"] == "?0"
    assert headers["Sec-CH-UA-Platform"] == '"Windows"'


def test_strip_language_weights() -> None:
    assert scraper._strip_language_weights("tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7") == "tr-TR,tr,en-US,en"


def test_apply_browser_headers_and_stealth_invokes_cdp_commands() -> None:
    driver = MagicMock()
    driver.capabilities = {"browserVersion": "134.0.6998.89"}

    scraper.apply_browser_headers_and_stealth(driver, accept_language="tr-TR,tr;q=0.9")

    cdp_calls = [(call.args[0], call.args[1]) for call in driver.execute_cdp_cmd.call_args_list]
    command_names = [name for name, _ in cdp_calls]
    assert command_names == [
        "Network.enable",
        "Network.setUserAgentOverride",
        "Network.setExtraHTTPHeaders",
        "Page.addScriptToEvaluateOnNewDocument",
    ]

    ua_payload = cdp_calls[1][1]
    assert "Chrome/134.0.0.0" in ua_payload["userAgent"]
    assert ua_payload["acceptLanguage"] == "tr-TR,tr;q=0.9"
    assert ua_payload["userAgentMetadata"]["fullVersion"] == "134.0.6998.89"

    extra_headers = cdp_calls[2][1]["headers"]
    assert extra_headers["Accept-Language"] == "tr-TR,tr;q=0.9"
    assert extra_headers["DNT"] == "1"


def test_detect_logged_in_username_skips_reserved_routes() -> None:
    driver = MagicMock()
    driver.current_url = "https://www.instagram.com/"
    driver.execute_script.return_value = ["/explore/", "/reels/", "/bilge_kagan/"]

    assert scraper.detect_logged_in_username(driver) == "bilge_kagan"


def test_turkish_ui_keywords_present_in_scraper_scripts() -> None:
    assert "takipçi" in scraper._FIND_FOLLOW_TRIGGER_JS
    assert "takip" in scraper._FIND_FOLLOW_TRIGGER_JS
    assert "profil" in scraper._DETECT_PROFILE_CANDIDATES_JS
    assert "senin için önerilenler" in scraper._EXTRACT_DIALOG_HREFS_JS
