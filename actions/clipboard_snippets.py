"""Clipboard snippet actions."""

from __future__ import annotations

from utils.hotkey_helpers import press_hotkey


def copy_text(text: str) -> None:
    try:
        import pyperclip
    except ImportError as exc:
        raise RuntimeError(
            "Clipboard snippets need the 'pyperclip' package. "
            "Install it with: pip install -r requirements.txt"
        ) from exc

    pyperclip.copy(text)


def paste_text(text: str) -> None:
    copy_text(text)
    press_hotkey("ctrl+v")


def paste_snippet(name: str, snippets: dict[str, str]) -> str:
    key = (name or "").strip().lower()
    if not key:
        raise ValueError("Snippet name cannot be empty.")

    normalized = {snippet_name.lower(): value for snippet_name, value in snippets.items()}
    if key not in normalized:
        available = ", ".join(sorted(normalized)) or "none configured"
        raise KeyError(f"No saved snippet named '{name}'. Available snippets: {available}")

    paste_text(str(normalized[key]))
    return key

