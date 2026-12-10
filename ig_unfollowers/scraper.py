"""Selenium automation for collecting Instagram followers and following lists."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import Literal

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .compare import extract_username_from_href, normalize_username

INSTAGRAM_LOGIN_URL = "https://www.instagram.com/accounts/login/"
INSTAGRAM_PROFILE_URL = "https://www.instagram.com/{username}/"
DEFAULT_ACCEPT_LANGUAGE = "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7"

ListKind = Literal["followers", "following"]
ProgressCallback = Callable[[ListKind, int], None]

_DETECT_PROFILE_CANDIDATES_JS = """
const profileLabels = new Set(['profile', 'profil']);
const candidates = [];

const anchors = Array.from(document.querySelectorAll('a[href]'));
for (const a of anchors) {
  const text = (a.innerText || '').trim().toLowerCase();
  const label = (a.getAttribute('aria-label') || '').trim().toLowerCase();
  const img = a.querySelector('img[alt]');
  const alt = img ? (img.getAttribute('alt') || '').trim().toLowerCase() : '';
  const hasProfileImg =
    alt.includes('profile picture') || alt.includes('profil resmi');
  if (profileLabels.has(text) || profileLabels.has(label) || hasProfileImg) {
    const href = a.getAttribute('href');
    if (href) candidates.push(href);
  }
}

const navAnchors = Array.from(
  document.querySelectorAll('nav a[href], [role="navigation"] a[href]')
);
for (const a of navAnchors) {
  const href = a.getAttribute('href') || '';
  if (href && href !== '/' && !href.startsWith('#')) {
    candidates.push(href);
  }
}
return candidates;
"""

_FIND_FOLLOW_TRIGGER_JS = """
const listKind = arguments[0]; // 'followers' or 'following'

const normalize = (str) =>
  (str || '').replace(/\\s+/g, ' ').trim().toLocaleLowerCase('tr-TR');

const matchesKind = (text) => {
  const t = normalize(text);
  if (!t || t.length > 40) return false;
  const isFollowersText =
    t.includes('takipçi') || t.includes('follower');
  const isFollowingText =
    !isFollowersText &&
    (t.includes('following') || /(^|[\\s\\d.,])takip($|[\\s\\d.,]|edilen|ettiğin)/.test(t));

  return listKind === 'followers' ? isFollowersText : isFollowingText;
};

// 1. Direct href match (works in most desktop layouts regardless of language).
const directHref = document.querySelector(`a[href*="/${listKind}"]`);
if (directHref) {
  return directHref;
}

// 2. Match clickable elements in the profile header by English/Turkish label.
const roots = [
  document.querySelector('main header'),
  document.querySelector('header'),
  document.querySelector('main'),
].filter(Boolean);

for (const root of roots) {
  const candidates = Array.from(
    root.querySelectorAll('a, button, [role="button"], [role="link"], li')
  );
  for (const el of candidates) {
    if (matchesKind(el.innerText || el.textContent)) {
      if (el.tagName === 'LI') {
        const inner = el.querySelector('a, button, [role="button"], [role="link"]');
        if (inner) return inner;
      }
      return el;
    }
  }

  // 3. Positional fallback on the 3-item profile stats list (posts, followers, following).
  const statLists = Array.from(root.querySelectorAll('ul'));
  for (const ul of statLists) {
    const items = Array.from(ul.querySelectorAll(':scope > li'));
    if (items.length >= 3) {
      const targetLi = items[listKind === 'followers' ? 1 : 2];
      const clickable =
        targetLi.querySelector('a, button, [role="button"], [role="link"]') || targetLi;
      if (clickable) return clickable;
    }
  }
}

return null;
"""

_FIND_SCROLL_CONTAINER_JS = """
const container = arguments[0];
const divs = Array.from(container.querySelectorAll('div'));
let candidates = divs.filter(el => {
  const style = window.getComputedStyle(el);
  const overflowY = style.overflowY;
  return (overflowY === 'auto' || overflowY === 'scroll') && el.clientHeight > 100;
});
if (candidates.length === 0) {
  candidates = divs.filter(
    el => el.scrollHeight > el.clientHeight + 10 && el.clientHeight > 100
  );
}
candidates.sort((a, b) => b.scrollHeight - a.scrollHeight);
if (candidates.length > 0) {
  return candidates[0];
}
if (container === document.body || container.tagName === 'MAIN') {
  return document.scrollingElement || document.documentElement;
}
return null;
"""

_EXTRACT_DIALOG_HREFS_JS = """
const container = arguments[0];
const suggestedLabels = new Set([
  'suggested for you',
  'senin için önerilenler',
  'önerilenler',
  'takip edebileceğin kişiler',
  'ilgini çekebilecek kişiler',
]);

const suggestedHeading = Array.from(container.querySelectorAll('span, div, h1, h2, h3, h4'))
  .find(el => suggestedLabels.has((el.textContent || '').trim().toLocaleLowerCase('tr-TR')));

const anchors = Array.from(container.querySelectorAll('a[href]'));
const hrefs = [];
for (const a of anchors) {
  if (suggestedHeading) {
    const pos = a.compareDocumentPosition(suggestedHeading);
    if ((pos & Node.DOCUMENT_POSITION_FOLLOWING) === 0) {
      continue;
    }
  }
  const href = a.getAttribute('href');
  if (href) {
    hrefs.push(href);
  }
}
return hrefs;
"""

_SCROLL_CONTAINER_JS = """
const el = arguments[0];
const step = Math.max(400, Math.floor(el.clientHeight * 0.85));
const nextTop = Math.min(el.scrollTop + step, el.scrollHeight);
el.scrollTop = nextTop;
return {
  scrollTop: el.scrollTop,
  scrollHeight: el.scrollHeight,
  clientHeight: el.clientHeight
};
"""

_HIDE_WEBDRIVER_JS = """
Object.defineProperty(navigator, 'webdriver', {
  get: () => undefined,
  configurable: true
});
"""


def build_user_agent(chrome_version: str = "131.0.0.0") -> str:
    """Build a realistic desktop Chrome User-Agent string matching the major version."""
    major = chrome_version.split(".", 1)[0] or "131"
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{major}.0.0.0 Safari/537.36"
    )


def build_http_headers(
    accept_language: str = DEFAULT_ACCEPT_LANGUAGE,
    chrome_version: str = "131.0.0.0",
) -> dict[str, str]:
    """Return realistic browser HTTP headers applied to the Chrome session."""
    major = chrome_version.split(".", 1)[0] or "131"
    return {
        "User-Agent": build_user_agent(chrome_version),
        "Accept-Language": accept_language,
        "DNT": "1",
        "Sec-CH-UA": f'"Google Chrome";v="{major}", "Chromium";v="{major}", "Not_A Brand";v="24"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
    }


def _build_extra_cdp_headers(accept_language: str = DEFAULT_ACCEPT_LANGUAGE) -> dict[str, str]:
    """Headers safe to apply globally across document, XHR, and CDN requests via CDP."""
    return {
        "Accept-Language": accept_language,
        "DNT": "1",
    }


def _strip_language_weights(accept_language: str) -> str:
    """Convert an Accept-Language header into Chrome's intl.accept_languages pref string."""
    tags = [part.split(";", 1)[0].strip() for part in accept_language.split(",")]
    cleaned = [tag for tag in tags if tag]
    return ",".join(cleaned) if cleaned else "tr-TR,tr,en-US,en"


def apply_browser_headers_and_stealth(
    driver: webdriver.Chrome,
    accept_language: str = DEFAULT_ACCEPT_LANGUAGE,
) -> None:
    """Configure CDP HTTP headers, User-Agent Client Hints, and webdriver hiding."""
    browser_version = str(driver.capabilities.get("browserVersion") or "131.0.0.0")
    major = browser_version.split(".", 1)[0] or "131"
    user_agent = build_user_agent(browser_version)

    try:
        driver.execute_cdp_cmd("Network.enable", {})
        driver.execute_cdp_cmd(
            "Network.setUserAgentOverride",
            {
                "userAgent": user_agent,
                "acceptLanguage": accept_language,
                "platform": "Win32",
                "userAgentMetadata": {
                    "brands": [
                        {"brand": "Google Chrome", "version": major},
                        {"brand": "Chromium", "version": major},
                        {"brand": "Not_A Brand", "version": "24"},
                    ],
                    "fullVersionList": [
                        {"brand": "Google Chrome", "version": browser_version},
                        {"brand": "Chromium", "version": browser_version},
                        {"brand": "Not_A Brand", "version": "24.0.0.0"},
                    ],
                    "fullVersion": browser_version,
                    "platform": "Windows",
                    "platformVersion": "15.0.0",
                    "architecture": "x86",
                    "model": "",
                    "mobile": False,
                    "bitness": "64",
                    "wow64": False,
                },
            },
        )
        driver.execute_cdp_cmd(
            "Network.setExtraHTTPHeaders",
            {"headers": _build_extra_cdp_headers(accept_language)},
        )
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": _HIDE_WEBDRIVER_JS},
        )
    except Exception:
        # Proceed gracefully if a driver build restricts CDP commands.
        pass


def create_chrome_driver(
    user_data_dir: str | None = None,
    accept_language: str = DEFAULT_ACCEPT_LANGUAGE,
) -> webdriver.Chrome:
    """Create and configure a visible Chrome WebDriver with realistic headers."""
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    primary_lang = accept_language.split(",", 1)[0].split(";", 1)[0].strip() or "tr-TR"
    options.add_argument(f"--lang={primary_lang}")
    options.add_experimental_option(
        "prefs",
        {"intl.accept_languages": _strip_language_weights(accept_language)},
    )
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if user_data_dir:
        options.add_argument(f"--user-data-dir={user_data_dir}")

    driver = webdriver.Chrome(options=options)
    apply_browser_headers_and_stealth(driver, accept_language=accept_language)
    return driver


def open_login_page(driver: webdriver.Chrome) -> None:
    """Open Instagram's login page in Chrome."""
    driver.get(INSTAGRAM_LOGIN_URL)


def detect_logged_in_username(driver: webdriver.Chrome) -> str | None:
    """Attempt to detect the currently logged-in Instagram username from the DOM or URL."""
    current_url_username = extract_username_from_href(driver.current_url)
    if current_url_username:
        return current_url_username

    try:
        candidates = driver.execute_script(_DETECT_PROFILE_CANDIDATES_JS) or []
    except Exception:
        candidates = []

    if isinstance(candidates, list):
        for href in candidates:
            if isinstance(href, str):
                username = extract_username_from_href(href)
                if username:
                    return username
    return None


def _find_follow_trigger(driver: webdriver.Chrome, list_kind: ListKind) -> WebElement | None:
    """Locate the followers or following trigger element in any supported language."""
    try:
        element = driver.execute_script(_FIND_FOLLOW_TRIGGER_JS, list_kind)
        if isinstance(element, WebElement):
            return element
    except Exception:
        pass
    return None


def navigate_to_profile(
    driver: webdriver.Chrome,
    username: str,
    timeout: int = 20,
) -> str:
    """Navigate to the given Instagram user's profile and wait for follow triggers."""
    cleaned = normalize_username(username)
    if not cleaned:
        raise ValueError(f"Invalid Instagram username: {username!r}")

    profile_url = INSTAGRAM_PROFILE_URL.format(username=cleaned)
    driver.get(profile_url)

    wait = WebDriverWait(driver, timeout)
    try:
        wait.until(
            lambda d: _find_follow_trigger(d, "followers") is not None
            or _find_follow_trigger(d, "following") is not None
        )
    except TimeoutException as exc:
        raise RuntimeError(
            f"Could not load followers/following links for @{cleaned}. "
            "Make sure you are signed in and the username is correct."
        ) from exc

    return cleaned


def _click_element(driver: webdriver.Chrome, element: WebElement) -> None:
    try:
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", element)
    except Exception:
        driver.execute_script("arguments[0].click();", element)


def _close_modal_or_return(driver: webdriver.Chrome, profile_url: str, timeout: int = 5) -> None:
    """Close the active Instagram modal dialog or return to the profile URL."""
    close_selectors = (
        'div[role="dialog"] button[aria-label="Close"]',
        'div[role="dialog"] [aria-label="Close"]',
        'div[role="dialog"] button[aria-label="Kapat"]',
        'div[role="dialog"] [aria-label="Kapat"]',
    )
    for selector in close_selectors:
        buttons = driver.find_elements(By.CSS_SELECTOR, selector)
        if buttons:
            try:
                _click_element(driver, buttons[0])
                WebDriverWait(driver, timeout).until_not(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'div[role="dialog"]'))
                )
                return
            except Exception:
                break

    if driver.find_elements(By.CSS_SELECTOR, 'div[role="dialog"]'):
        try:
            driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
            WebDriverWait(driver, timeout).until_not(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'div[role="dialog"]'))
            )
            return
        except Exception:
            pass

    if "/followers" in driver.current_url or "/following" in driver.current_url or driver.find_elements(
        By.CSS_SELECTOR, 'div[role="dialog"]'
    ):
        driver.get(profile_url)
        WebDriverWait(driver, 15).until(
            lambda d: _find_follow_trigger(d, "following") is not None
            or _find_follow_trigger(d, "followers") is not None
        )


def _wait_for_list_container(
    driver: webdriver.Chrome,
    list_kind: ListKind,
    timeout: int = 15,
) -> tuple[WebElement, bool]:
    """Wait for either a modal dialog or a dedicated list page and return (element, is_dialog)."""
    wait = WebDriverWait(driver, timeout)

    def _locate(d: webdriver.Chrome) -> tuple[WebElement, bool] | Literal[False]:
        dialogs = d.find_elements(By.CSS_SELECTOR, 'div[role="dialog"]')
        if dialogs:
            return dialogs[-1], True
        if f"/{list_kind}" in d.current_url:
            mains = d.find_elements(By.TAG_NAME, "main")
            return (mains[0] if mains else d.find_element(By.TAG_NAME, "body")), False
        return False

    return wait.until(_locate)


def collect_users_from_modal(
    driver: webdriver.Chrome,
    profile_username: str,
    list_kind: ListKind,
    scroll_pause: float = 1.1,
    max_stagnant_scrolls: int = 6,
    timeout: int = 15,
    on_progress: ProgressCallback | None = None,
) -> list[str]:
    """Open the followers or following list on the profile page and collect usernames."""
    profile_url = INSTAGRAM_PROFILE_URL.format(username=profile_username)
    current_lower = driver.current_url.lower()
    if (
        f"/{profile_username}" not in current_lower
        or "/followers" in current_lower
        or "/following" in current_lower
    ):
        navigate_to_profile(driver, profile_username, timeout=timeout)

    wait = WebDriverWait(driver, timeout)
    trigger = wait.until(lambda d: _find_follow_trigger(d, list_kind) or False)
    _click_element(driver, trigger)

    container, is_dialog = _wait_for_list_container(driver, list_kind, timeout=timeout)

    # Give the list a brief moment to render its initial batch of rows.
    time.sleep(1.2)

    seen: set[str] = set()
    ordered_users: list[str] = []
    stagnant_cycles = 0
    previous_scroll_height = -1

    while stagnant_cycles < max_stagnant_scrolls:
        try:
            hrefs: list[str] = driver.execute_script(_EXTRACT_DIALOG_HREFS_JS, container) or []
        except StaleElementReferenceException:
            container, is_dialog = _wait_for_list_container(driver, list_kind, timeout=timeout)
            hrefs = driver.execute_script(_EXTRACT_DIALOG_HREFS_JS, container) or []

        added_this_cycle = 0
        for href in hrefs:
            user = extract_username_from_href(href)
            if user and user != profile_username and user not in seen:
                seen.add(user)
                ordered_users.append(user)
                added_this_cycle += 1

        if on_progress and added_this_cycle > 0:
            on_progress(list_kind, len(ordered_users))

        try:
            scroll_container = driver.execute_script(_FIND_SCROLL_CONTAINER_JS, container)
        except StaleElementReferenceException:
            container, is_dialog = _wait_for_list_container(driver, list_kind, timeout=timeout)
            scroll_container = driver.execute_script(_FIND_SCROLL_CONTAINER_JS, container)

        if scroll_container is None:
            # Small accounts may fit entirely without a scrollable container.
            if added_this_cycle == 0:
                stagnant_cycles += 1
                if stagnant_cycles >= 2:
                    break
            else:
                stagnant_cycles = 0
            time.sleep(scroll_pause)
            continue

        metrics = driver.execute_script(_SCROLL_CONTAINER_JS, scroll_container)
        scroll_height = int(metrics.get("scrollHeight", 0))
        scroll_top = int(metrics.get("scrollTop", 0))
        client_height = int(metrics.get("clientHeight", 0))

        at_bottom = (scroll_top + client_height) >= (scroll_height - 4)
        height_grew = scroll_height > previous_scroll_height
        previous_scroll_height = scroll_height

        if added_this_cycle == 0 and not height_grew and at_bottom:
            stagnant_cycles += 1
        elif added_this_cycle == 0 and not height_grew:
            stagnant_cycles += 1
        else:
            stagnant_cycles = 0

        time.sleep(scroll_pause + random.uniform(0.0, 0.35))

    if is_dialog or f"/{list_kind}" in driver.current_url:
        _close_modal_or_return(driver, profile_url)

    return ordered_users


def fetch_follow_lists(
    driver: webdriver.Chrome,
    profile_username: str,
    scroll_pause: float = 1.1,
    on_progress: ProgressCallback | None = None,
) -> tuple[list[str], list[str]]:
    """Collect both followers and following lists for the given Instagram profile."""
    normalized = navigate_to_profile(driver, profile_username)
    followers = collect_users_from_modal(
        driver,
        profile_username=normalized,
        list_kind="followers",
        scroll_pause=scroll_pause,
        on_progress=on_progress,
    )
    following = collect_users_from_modal(
        driver,
        profile_username=normalized,
        list_kind="following",
        scroll_pause=scroll_pause,
        on_progress=on_progress,
    )
    return followers, following
