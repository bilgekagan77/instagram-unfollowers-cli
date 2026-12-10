# Instagram Unfollowers CLI

A Python CLI tool built with **Selenium** that opens Google Chrome, waits for you to sign in to Instagram, visits your profile, collects your **Followers** and **Following** lists, and prints the accounts you follow that do not follow you back.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Selenium 4 automatically manages ChromeDriver for your installed Google Chrome browser.

## Usage

```powershell
python main.py
```

Or specify your Instagram username upfront:

```powershell
python main.py --username your_username
```

Optional flags:

- `-u`, `--username`: Your Instagram username (auto-detected after login if omitted).
- `--scroll-pause`: Base pause in seconds between modal scroll steps (default: `1.1`).
- `--chrome-profile`: Path to a Chrome user-data directory if you want to reuse a Chrome profile.
- `--lang`: `Accept-Language` header sent by Chrome (default: `tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7`).

## Running Tests

```powershell
pytest
```
