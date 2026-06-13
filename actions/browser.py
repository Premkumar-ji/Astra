"""Browser automation actions."""

from __future__ import annotations

import subprocess
import shlex
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from utils.hotkey_helpers import press_hotkey, press_key, scroll, wait, write_text
from utils.web_automation import open_url, search_url

DEFAULT_SEARCH_ENGINES = {
    "google": "https://www.google.com/search?q={query}",
    "youtube": "https://www.youtube.com/results?search_query={query}",
    "amazon": "https://www.amazon.com/s?k={query}",
}

DEFAULT_SITES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "amazon": "https://www.amazon.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
}


def open_incognito_browser(command: str | None = None) -> None:
    open_private_window(command=command)


def open_private_window(command: str | None = None) -> None:
    if command:
        args = shlex.split(command, posix=False)
        subprocess.Popen(args)
        return
    press_hotkey("ctrl+shift+n")


def open_site(target: str, saved_sites: dict[str, str] | None = None) -> str:
    site = (target or "").strip()
    if not site:
        raise ValueError("Site name or URL cannot be empty.")

    sites = {
        **DEFAULT_SITES,
        **{name.lower(): url for name, url in (saved_sites or {}).items()},
    }
    url = sites.get(site.lower(), site)
    return open_url(url)


def open_saved_tab(name: str, saved_tabs: dict[str, str]) -> str:
    key = (name or "").strip().lower()
    tabs = {tab_name.lower(): url for tab_name, url in (saved_tabs or {}).items()}
    if key not in tabs:
        available = ", ".join(sorted(tabs)) or "none configured"
        raise KeyError(f"No saved tab named '{name}'. Available tabs: {available}")

    return open_url(tabs[key])


def search(provider: str, query: str, search_engines: dict[str, str] | None = None) -> str:
    engine = (provider or "google").strip().lower()
    terms = (query or "").strip()
    if not terms:
        raise ValueError("Search query cannot be empty.")

    engines = {**DEFAULT_SEARCH_ENGINES, **(search_engines or {})}
    if engine not in engines:
        raise KeyError(f"Unknown search provider '{provider}'.")

    url = search_url(engines[engine], terms)
    return open_url(url)


def close_current_tab() -> None:
    press_hotkey("ctrl+w")


def reopen_last_closed_tab() -> None:
    press_hotkey("ctrl+shift+t")


def history_back() -> None:
    press_hotkey("alt+left")


def history_forward() -> None:
    press_hotkey("alt+right")


def refresh_page() -> None:
    press_hotkey("ctrl+r")


def scroll_page(direction: str, amount: int = 6) -> None:
    clicks = -1 if direction.lower() == "down" else 1
    for _ in range(abs(amount)):
        scroll(clicks)
        wait(0.05)


def bookmark_current_page() -> None:
    press_hotkey("ctrl+d")
    wait(0.2)
    press_key("enter")


def save_current_page_as_pdf(directory: str | None = None) -> Path:
    folder = Path(directory or "~/Downloads").expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"page-{datetime.now():%Y%m%d-%H%M%S}.pdf"
    pdf_path = folder / filename

    press_hotkey("ctrl+p")
    wait(1.2)
    press_key("enter")
    wait(1.0)
    write_text(str(pdf_path))
    press_key("enter")
    return pdf_path


def first_youtube_video_url(query: str) -> str | None:
    """Return the first YouTube video URL for a search query, if it can be found."""
    terms = (query or "").strip()
    if not terms:
        raise ValueError("Song query cannot be empty.")

    search_page = f"https://www.youtube.com/results?search_query={quote_plus(terms)}"
    request = Request(
        search_page,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            ),
        },
    )

    try:
        with urlopen(request, timeout=8) as response:
            html = response.read().decode("utf-8", errors="ignore")
    except OSError:
        return None

    for marker in ('"videoId":"', '"videoId": "'):
        if marker not in html:
            continue
        for raw_video_id in html.split(marker)[1:]:
            video_id = raw_video_id.split('"', 1)[0]
            if len(video_id) == 11:
                return f"https://www.youtube.com/watch?v={video_id}&autoplay=1"

    return None


def play_song(query: str) -> str:
    """Open the first YouTube video result for a song/search query."""
    terms = (query or "").strip()
    if not terms:
        raise ValueError("Song query cannot be empty.")

    direct_url = first_youtube_video_url(terms)
    if direct_url:
        open_url(direct_url)
        return f"Playing {terms} on YouTube."

    url = search_url(DEFAULT_SEARCH_ENGINES["youtube"], terms)
    open_url(url)
    wait(2.0)

    # Fallback if YouTube's search HTML cannot be parsed: focus page search
    # result links and press Enter. This is less reliable, but keeps the voice
    # command useful when direct lookup fails.
    press_key("tab", presses=5, interval=0.05)
    wait(0.3)
    press_key("enter")

    return f"Opened YouTube results for {terms} and selected the first result."
