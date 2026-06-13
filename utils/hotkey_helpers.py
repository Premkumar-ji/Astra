"""Hotkey helpers.

Uses `keyboard` package (Windows-friendly) when available, otherwise falls
back to `pyautogui`.

All functions are best-effort and depend on your installed packages.
"""

from __future__ import annotations

import time


def wait(seconds: float) -> None:
    time.sleep(seconds)


def scroll(clicks: int) -> None:
    """Scroll the mouse wheel.

    Uses `pyautogui.scroll` when available.
    """
    try:
        import pyautogui  # type: ignore

        pyautogui.scroll(clicks)
    except Exception:
        return


def press_hotkey(hotkey: str) -> None:
    """Press a hotkey combination or a single named key.

    Examples:
      - "ctrl+l"
      - "ctrl+w"
      - "win+left"
      - "media_play_pause"  (Windows media key)
      - "media_next_track"
      - "media_prev_track"
      - "media_mute"
      - "media_volume_up"
      - "media_volume_down"

    For media keys, `keyboard` supports names like:
      media_play_pause, media_next_track, media_prev_track, media_mute,
      media_volume_up, media_volume_down.
    """

    hotkey = (hotkey or "").strip().lower()
    if not hotkey:
        return

    # 1. Native Windows API for Media Keys (Most Reliable for Windows)
    if hotkey.startswith("media_"):
        try:
            import os
            if os.name == "nt":
                import ctypes
                vk_codes = {
                    "media_play_pause": 0xB3,
                    "media_next_track": 0xB0,
                    "media_prev_track": 0xB1,
                    "media_mute": 0xAD,
                    "media_volume_up": 0xAF,
                    "media_volume_down": 0xAE,
                }
                vk = vk_codes.get(hotkey)
                if vk:
                    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(vk, 0, 2, 0) # Key up
                    return
        except Exception:
            pass

    # Try `keyboard` first — it handles both combos and media keys natively.
    try:
        import keyboard  # type: ignore

        keyboard.press_and_release(hotkey)
        return
    except Exception:
        pass

    # Fallback: `pyautogui` (limited — no media key support).
    try:
        import pyautogui  # type: ignore

        if hotkey.startswith("media_"):
            # pyautogui does not support media keys; nothing we can do here.
            return

        keys = hotkey.split("+")
        pyautogui.hotkey(*keys)
        return
    except Exception:
        return


def press_key(key: str, presses: int = 1, interval: float = 0.05) -> None:
    """Press a single key one or more times.

    Parameters
    ----------
    key:
        The key name (e.g. ``"enter"``, ``"tab"``, ``"space"``).
    presses:
        How many times to press the key.
    interval:
        Seconds to wait between repeated presses.
    """
    key = (key or "").strip().lower()
    if not key:
        return

    try:
        import keyboard  # type: ignore

        for i in range(presses):
            keyboard.press_and_release(key)
            if i < presses - 1:
                time.sleep(interval)
        return
    except Exception:
        pass

    try:
        import pyautogui  # type: ignore

        pyautogui.press(key, presses=presses, interval=interval)
        return
    except Exception:
        return


def write_text(text: str) -> None:
    text = text or ""
    try:
        import pyautogui  # type: ignore

        pyautogui.write(text)
    except Exception:
        # Last resort: no-op
        return
