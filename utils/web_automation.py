"""Web automation base helpers."""

from __future__ import annotations

import shutil
import subprocess
import webbrowser
from urllib.parse import quote_plus


def normalize_url(url: str) -> str:
    value = (url or "").strip()
    if not value:
        raise ValueError("URL cannot be empty.")
    if "://" not in value:
        value = f"https://{value}"
    return value


def _find_browser_executable() -> str | None:
    """Find a Chromium-based browser executable (Chrome or Edge) on Windows."""
    from pathlib import Path

    browser_paths = [
        Path.home() / "AppData/Local/Google/Chrome/Application/chrome.exe",
        Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
        Path.home() / "AppData/Local/Microsoft/Edge/Application/msedge.exe",
        Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
        Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    ]

    for path in browser_paths:
        if path.exists():
            return str(path)

    for browser_name in ["chrome", "msedge", "edge", "firefox"]:
        executable = shutil.which(browser_name)
        if executable:
            return executable

    return None


def open_url(url: str, new_tab: bool = True) -> str:
    """Open *url* in the user's browser.

    When *new_tab* is ``True`` (the default) the URL is opened in a **new tab**
    of the already-running browser rather than spawning a brand-new window.
    This is important for music tasks: play/pause/mute/next-song hotkeys only
    work when the media is in the *active* tab of the *existing* browser window.

    Strategy (in order of preference):
    1. ``webbrowser.open(url, new=2)`` — asks the OS to open the URL in a new
       tab of the default browser.  This is the most reliable cross-platform
       approach and reuses the existing window on every major browser.
    2. Direct browser executable with ``--new-tab`` flag — used only when the
       ``webbrowser`` module fails.
    3. ``start`` shell command — last-resort Windows fallback.
    """
    normalized = normalize_url(url)

    # 1. webbrowser module — new=2 means "new tab if possible"
    try:
        opened = webbrowser.open(normalized, new=2)
        if opened:
            return normalized
    except Exception:
        pass

    # 2. Direct browser launch with --new-tab (Chrome / Edge / Firefox all
    #    support this flag and will reuse an existing window).
    browser_exe = _find_browser_executable()
    if browser_exe:
        try:
            flag = "--new-tab" if new_tab else ""
            cmd = [browser_exe, flag, normalized] if flag else [browser_exe, normalized]
            subprocess.Popen(cmd)
            return normalized
        except Exception:
            pass

    # 3. Windows shell fallback
    try:
        subprocess.Popen(f'start "" "{normalized}"', shell=True)
        return normalized
    except Exception as exc:
        raise RuntimeError(f"Failed to open browser with URL: {normalized}") from exc


def search_url(template: str, query: str) -> str:
    return template.format(query=quote_plus(query.strip()))
