"""Media control actions.

This module uses hotkeys for practical control of common media players.

NOTE: Voice command recognition is handled in `core/command_parser.py`.
This module only executes the actions.
"""

from __future__ import annotations

from utils.hotkey_helpers import press_hotkey, wait


def play() -> None:
    # Global media play/pause hotkey
    press_hotkey("media_play_pause")


def pause() -> None:
    # Many players use the same play/pause toggle.
    press_hotkey("media_play_pause")


def stop() -> None:
    # Best-effort: stop hotkey is not universal; map to media_play_pause toggle.
    press_hotkey("media_play_pause")


def mute() -> None:
    press_hotkey("media_mute")


def volume_up() -> None:
    press_hotkey("media_volume_up")


def volume_down() -> None:
    press_hotkey("media_volume_down")


def next_track() -> None:
    press_hotkey("media_next_track")


def previous_track() -> None:
    press_hotkey("media_prev_track")

