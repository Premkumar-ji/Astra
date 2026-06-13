"""Keyword and phrase based command parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ParsedIntent:
    name: str
    confidence: float = 1.0
    entities: dict = field(default_factory=dict)


class CommandParser:
    DEFAULT_SITE_NAMES = {"google", "youtube", "amazon", "gmail", "github"}
    DEFAULT_WAKE_PREFIXES = {
        "igris",
        "iris",
        "egress",
        "igress",
        "agris",
        "hey igris",
        "hey iris",
        "ingress",
        "i guess",
        "actress",
        "idris",
        "igross",
        "egrets",
        "aggress",
        "aigris",
        "igloo",
        "i-grace",
        "eagles",
        "i-grid",
        "address",
        "highest",
        "idrees",
        "eyeglass",
        "eyegris",
        "i-press",
        "igrit",
        "egrit",
        "i-grist",
        "agrest",
        "eyeless",
        "high-rise",
        "i-crease",
        "i-christ",
        "e-grace",
        "e-grist",
        "ig-risk",
        "it-is",
        "is-this",
        "i-risk",
        "i-grizz",
        "egrez",
        "igrez",
        "i-criss",
        "a-dress",
        "i-great",
        "i-growth",
        "egres",
        "ingres",
        "igris-s",
        "i-graced",
        "i-creast",
        "e-crease",
        "i-grizzly",
    }

    def __init__(self, settings: dict | None = None):
        self.settings = settings or {}
        self.saved_sites = self._keys("browser", "saved_sites")
        self.saved_tabs = self._keys("browser", "saved_tabs")
        self.saved_apps = self._keys("apps")
        self.snippets = self._keys("snippets")
        self.search_engines = self._keys("browser", "search_engines")
        wake_word = str(self.settings.get("wake_word", {}).get("word", "")).lower().strip()
        self.wake_prefixes = set(self.DEFAULT_WAKE_PREFIXES)
        if wake_word:
            self.wake_prefixes.add(wake_word)
            self.wake_prefixes.add(f"hey {wake_word}")

    def _keys(self, *path: str) -> set[str]:
        value = self.settings
        for part in path:
            if not isinstance(value, dict):
                return set()
            value = value.get(part, {})
        if not isinstance(value, dict):
            return set()
        return {str(key).lower() for key in value}

    def parse(self, text: str) -> ParsedIntent:
        original = (text or "").strip()
        t = self._normalize(original)
        whatsapp_intent = self._parse_whatsapp(original, t)
        if whatsapp_intent:
            return whatsapp_intent

        structured_actions = self.parse_structured_actions(original)
        structured_mode = bool(self.settings.get("structured_mode", True))
        if structured_mode:
            if len(structured_actions) > 1:
                return ParsedIntent(
                    name="structured.compound",
                    confidence=0.98,
                    entities={"actions": structured_actions},
                )
            structured = structured_actions[0]
            if structured["intent"] != "UNKNOWN":
                return ParsedIntent(
                    name="structured.command",
                    confidence=0.98,
                    entities={"action": structured},
                )

        if not t:
            if structured_mode:
                return ParsedIntent(
                    name="structured.unknown",
                    confidence=0.0,
                    entities={"action": {"intent": "UNKNOWN", "message": "Could not understand command"}},
                )
            return ParsedIntent(name="unknown", confidence=0.0)

        split_commands = self.split_commands(t)
        if len(split_commands) > 1:
            return ParsedIntent(
                name="compound",
                confidence=0.85,
                entities={"intents": [self.parse(command) for command in split_commands]},
            )

        if t in {"stop", "exit", "quit", "goodbye", "shut down assistant"}:
            return ParsedIntent(name="assistant.exit", confidence=1.0)

        if t in {"sleep", "go to sleep", "stop listening", "pause listening"}:
            return ParsedIntent(name="assistant.sleep", confidence=1.0)

        if "help" in t or "what can you do" in t:
            return ParsedIntent(name="assistant.help", confidence=0.9)

        media_intent = self._parse_media(t)
        if media_intent:
            return media_intent

        browser_intent = self._parse_browser(t)
        if browser_intent:
            return browser_intent


        snippet_intent = self._parse_snippet(t)
        if snippet_intent:
            return snippet_intent

        window_intent = self._parse_window(t)
        if window_intent:
            return window_intent

        screenshot_intent = self._parse_screenshot(t)
        if screenshot_intent:
            return screenshot_intent

        app_intent = self._parse_app(t)
        if app_intent:
            return app_intent

        if structured_mode:
            return ParsedIntent(
                name="structured.unknown",
                confidence=0.0,
                entities={"action": {"intent": "UNKNOWN", "message": "Could not understand command"}},
            )
        return ParsedIntent(name="unknown", confidence=0.2)

    def _parse_whatsapp(self, original: str, normalized: str) -> ParsedIntent | None:
        """Parse conversational WhatsApp message requests without executing them."""
        if not normalized:
            return None

        delete_intent = self._parse_whatsapp_delete(original, normalized)
        if delete_intent:
            return delete_intent

        is_whatsapp = "whatsapp" in normalized or "whats app" in normalized
        has_message_request = bool(
            re.match(r"^(?:tell|text|message|dm)\s+", normalized)
            or re.search(r"\bsend\b.+\bmessage\b", normalized)
            or re.search(r"\bwhatsapp\b.+\b(?:text|message|chat)\b", normalized)
        )
        if not has_message_request:
            return None
        if re.match(r"^tell\s+(?:me|us)\b", normalized):
            return None

        raw = re.sub(r"\s+", " ", (original or "").strip())
        raw = self._strip_wake_prefix(raw)
        lower = raw.lower()

        recipient = None
        message = None

        patterns = (
            r"^(?:send\s+(?:a\s+)?(?:whatsapp\s+)?message\s+to|message|text|dm)\s+(?P<recipient>.+?)(?:\s+(?:saying|that|with message|message|text)\s+|:\s*|,\s*)(?P<message>.+)$",
            r"^(?:tell)\s+(?P<recipient>.+?)\s+(?P<message>.+)$",
            r"^(?:open\s+whatsapp\s+(?:and\s+)?(?:text|message|chat\s+with)|whatsapp\s+(?:text|message))\s+(?P<recipient>.+?)(?:\s+(?:saying|that|with message|message|text)\s+|:\s*|,\s*)(?P<message>.+)$",
            r"^(?:send\s+(?:a\s+)?(?:whatsapp\s+)?message\s+to|message|text|dm)\s+(?P<recipient>.+)$",
            r"^(?:open\s+whatsapp\s+(?:and\s+)?(?:text|message|chat\s+with)|whatsapp\s+(?:text|message))\s+(?P<recipient>.+)$",
        )
        for pattern in patterns:
            match = re.match(pattern, lower, flags=re.IGNORECASE)
            if not match:
                continue
            spans = {key: match.span(key) for key in match.groupdict() if match.group(key)}
            if "recipient" in spans:
                start, end = spans["recipient"]
                recipient = raw[start:end].strip(" .,:;")
            if "message" in spans:
                start, end = spans["message"]
                message = raw[start:end].strip()
            break

        if is_whatsapp and not recipient:
            to_match = re.search(r"\bto\s+(.+)$", raw, flags=re.IGNORECASE)
            if to_match:
                recipient = to_match.group(1).strip(" .,:;")

        if is_whatsapp or recipient or message:
            return ParsedIntent(
                name="messaging.whatsapp",
                confidence=0.92,
                entities={
                    "recipient": recipient,
                    "message": message,
                    "channel": "whatsapp",
                },
            )
        return None

    def _parse_whatsapp_delete(self, original: str, normalized: str) -> ParsedIntent | None:
        if "whatsapp" not in normalized and "whats app" not in normalized:
            return None
        if not re.search(r"\b(delete|remove|unsend)\b", normalized):
            return None
        if not re.search(r"\b(last|latest|recent|previous)\b", normalized):
            return None
        if "message" not in normalized:
            return None

        raw = re.sub(r"\s+", " ", (original or "").strip())
        raw = self._strip_wake_prefix(raw)
        recipient = None
        match = re.search(r"\b(?:from|to|for|with)\s+(?P<recipient>.+)$", raw, flags=re.IGNORECASE)
        if match:
            recipient = match.group("recipient").strip(" .,:;")

        return ParsedIntent(
            name="messaging.whatsapp_delete_last",
            confidence=0.88,
            entities={"recipient": recipient, "channel": "whatsapp"},
        )

    def parse_structured_actions(self, text: str) -> list[dict]:
        normalized = self._normalize(text)
        if not normalized:
            return [{"intent": "UNKNOWN", "message": "Could not understand command"}]
        parts = [piece.strip() for piece in re.split(r"\b(?:and|then|also|,)\b", normalized) if piece.strip()]
        actions = [self.parse_structured_action(piece) for piece in parts]
        return actions or [{"intent": "UNKNOWN", "message": "Could not understand command"}]

    def parse_structured_action(self, text: str) -> dict:
        normalized = self._normalize(text)
        if not normalized:
            return {"intent": "UNKNOWN", "message": "Could not understand command"}

        value = self._extract_percentage_decimal(text, normalized)
        if self._is_volume_command(normalized):
            direction = self._extract_direction(normalized)
            if value is not None:
                return {
                    "intent": "CHANGE_VOLUME",
                    "entity": "volume",
                    "value": value,
                    "direction": None,
                    "step": None,
                }
            if direction is not None:
                return {
                    "intent": "CHANGE_VOLUME",
                    "entity": "volume",
                    "value": None,
                    "direction": direction,
                    "step": 0.10,
                }
            return {"intent": "UNKNOWN", "message": "Could not understand command"}

        if self._is_brightness_command(normalized):
            direction = self._extract_direction(normalized)
            if value is not None:
                brightness = int(round(value * 100))
                return {
                    "intent": "CHANGE_BRIGHTNESS",
                    "entity": "brightness",
                    "value": brightness,
                    "direction": None,
                    "step": None,
                }
            if direction is not None:
                return {
                    "intent": "CHANGE_BRIGHTNESS",
                    "entity": "brightness",
                    "value": None,
                    "direction": direction,
                    "step": 0.10,
                }
            if "full" in normalized or "max" in normalized:
                return {
                    "intent": "CHANGE_BRIGHTNESS",
                    "entity": "brightness",
                    "value": 100,
                    "direction": None,
                    "step": None,
                }
            return {"intent": "UNKNOWN", "message": "Could not understand command"}

        if self._is_open_command(normalized):
            app_name = self._extract_app_name(normalized, action="open")
            if app_name:
                return {
                    "intent": "OPEN_APP",
                    "entity": app_name,
                    "value": None,
                    "direction": None,
                    "step": None,
                }
            return {"intent": "UNKNOWN", "message": "Could not understand command"}

        if self._is_close_command(normalized):
            app_name = self._extract_app_name(normalized, action="close")
            if app_name:
                return {
                    "intent": "CLOSE_APP",
                    "entity": app_name,
                    "value": None,
                    "direction": None,
                    "step": None,
                }
            return {"intent": "UNKNOWN", "message": "Could not understand command"}

        window_action = self._extract_window_action(normalized)
        if window_action:
            return {
                "intent": "WINDOW_MANAGEMENT",
                "entity": "window",
                "value": window_action,
                "direction": window_action if window_action in {"left", "right"} else None,
                "step": None,
            }

        system_action = self._extract_system_control_action(normalized)
        if system_action:
            return {
                "intent": "SYSTEM_CONTROL",
                "entity": "system",
                "value": system_action,
                "direction": None,
                "step": None,
            }

        return {"intent": "UNKNOWN", "message": "Could not understand command"}

    def _extract_percentage_decimal(self, raw_text: str, normalized: str) -> float | None:
        raw = (raw_text or "").lower()
        explicit = re.search(r"\b(\d{1,3})\s*(?:%|percent|percentage)\b", raw)
        if explicit:
            percentage = max(0, min(100, int(explicit.group(1))))
            return round(percentage / 100.0, 2)

        number_match = re.search(r"\b(\d{1,3})\b", normalized)
        if not number_match:
            return None
        percentage = max(0, min(100, int(number_match.group(1))))
        if self._is_volume_command(normalized):
            return round(percentage / 100.0, 2)
        if self._is_brightness_command(normalized):
            return round(percentage / 100.0, 2)
        return None

    def _extract_direction(self, text: str) -> str | None:
        up_tokens = {"badhao", "increase", "up", "tez", "upar"}
        down_tokens = {"ghatao", "kam", "down", "slow", "neeche"}
        tokens = set(text.split())
        if tokens & up_tokens:
            return "up"
        if tokens & down_tokens:
            return "down"
        return None

    def _is_volume_command(self, text: str) -> bool:
        return any(token in text for token in ("volume", "sound", "awaz", "audio"))

    def _is_brightness_command(self, text: str) -> bool:
        return any(token in text for token in ("brightness", "screen brightness", "roshni", "light"))

    def _is_open_command(self, text: str) -> bool:
        return bool(re.search(r"\b(open|launch|start|khol)\b", text))

    def _is_close_command(self, text: str) -> bool:
        return bool(re.search(r"\b(close|band|quit|terminate)\b", text))

    def _extract_app_name(self, text: str, action: str) -> str | None:
        if action == "open":
            match = re.search(r"(?:open|launch|start|khol)\s+(?:app\s+)?(.+)", text)
        else:
            match = re.search(r"(?:close|band|quit|terminate)\s+(?:app\s+)?(.+)", text)
        if not match:
            return None
        name = match.group(1).strip()
        name = re.sub(r"\b(karo|karo na|please|app)\b", " ", name)
        name = re.sub(r"\s+", " ", name).strip()
        if not name:
            return None
        if name in {"window", "active window", "current window"}:
            return None
        return name

    def _extract_window_action(self, text: str) -> str | None:
        if "maximize" in text or "maximise" in text:
            return "maximize"
        if "minimize" in text or "minimise" in text:
            return "minimize"
        if "split" in text and ("left" in text or "right" in text):
            return "left" if "left" in text else "right"
        if re.search(r"\b(left|right)\b", text) and "window" in text:
            return "left" if "left" in text else "right"
        return None

    def _extract_system_control_action(self, text: str) -> str | None:
        if any(phrase in text for phrase in ("shutdown", "power off", "band kar")):
            return "shutdown"
        if any(phrase in text for phrase in ("restart", "reboot")):
            return "restart"
        if any(phrase in text for phrase in ("sleep pc", "sleep system", "sleep")):
            return "sleep"
        if any(phrase in text for phrase in ("lock pc", "lock system", "lock")):
            return "lock"
        return None

    def _normalize(self, text: str) -> str:
        cleaned = text.lower().strip()
        cleaned = re.sub(r"[^\w\s:/.-]", " ", cleaned)
        cleaned = re.sub(r"\b(please|kindly|can you|could you|would you)\b", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = self._strip_wake_prefix(cleaned)
        replacements = {
            "you tube": "youtube",
            "u tube": "youtube",
            "you to": "youtube",
            "g mail": "gmail",
            "gee mail": "gmail",
            "git hub": "github",
            "am azon": "amazon",
            "a mazon": "amazon",
            "v s code": "vs code",
            "versus code": "vs code",
            "setting": "settings",
            "windows setting": "settings",
            "windows settings": "settings",
            "the active": "active",
            "the current": "current",
            "the window": "window",
        }
        for spoken, normalized in replacements.items():
            cleaned = re.sub(rf"\b{re.escape(spoken)}\b", normalized, cleaned)
        cleaned = self._strip_wake_prefix(cleaned)
        return cleaned

    def _strip_wake_prefix(self, text: str) -> str:
        cleaned = text.strip()
        for prefix in sorted(self.wake_prefixes, key=len, reverse=True):
            pattern = rf"^(?:ok(?:ay)?\s+)?{re.escape(prefix)}\s+"
            cleaned = re.sub(pattern, "", cleaned).strip()
        return cleaned

    def split_commands(self, text: str) -> list[str]:
        """Split speech-recognized text into safer individual commands."""
        t = self._normalize(text)
        if not t:
            return []

        pieces = self._split_on_repeated_command_starters(t)
        commands: list[str] = []
        for piece in pieces:
            commands.extend(self._expand_open_targets(piece))

        # Deduplicate to avoid executing the exact same command multiple times
        # (e.g., caused by speech stutters like "open notepad notepad")
        unique_commands = []
        for cmd in commands:
            if cmd not in unique_commands:
                unique_commands.append(cmd)

        return unique_commands or [t]

    def _split_on_repeated_command_starters(self, text: str) -> list[str]:
        starters = (
            "open",
            "launch",
            "start",
            "play",
            "search",
            "close",
            "scroll",
            "take",
            "screenshot",
            "go",
            "refresh",
            "reload",
            "bookmark",
            "paste",
            "fill",
            "enter",
            "type",
            "sleep",
            "exit",
            "quit",
        )
        starter_pattern = "|".join(re.escape(starter) for starter in starters)
        text = re.sub(
            rf"\b(?:and then|then|and|also)\s+(?=(?:{starter_pattern})\b)",
            " ||| ",
            text,
        )
        connector_pieces = [piece.strip() for piece in text.split("|||") if piece.strip()]
        pieces: list[str] = []

        for piece in connector_pieces:
            if piece.startswith("search ") or " search " in piece:
                pieces.append(piece)
                continue

            matches = list(re.finditer(rf"\b(?:{starter_pattern})\b", piece))
            if len(matches) <= 1:
                pieces.append(piece)
                continue

            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(piece)
                command = piece[match.start() : end].strip()
                if command:
                    pieces.append(command)

        return pieces

    def _expand_open_targets(self, text: str) -> list[str]:
        if not text.startswith("open "):
            return [text]

        target_text = re.sub(r"^open (?:my )?", "", text).strip()
        if not target_text:
            return [text]

        aliases = self._open_target_aliases()
        tokens = [token for token in target_text.split() if token not in {"and", "also", "then"}]
        commands: list[str] = []
        unknown_tokens: list[str] = []
        index = 0
        max_alias_words = max((len(alias.split()) for alias in aliases), default=1)

        while index < len(tokens):
            best_alias = ""
            best_value = ""
            for length in range(min(max_alias_words, len(tokens) - index), 0, -1):
                candidate = " ".join(tokens[index : index + length])
                if candidate in aliases:
                    best_alias = candidate
                    best_value = aliases[candidate]
                    break

            if best_alias:
                if unknown_tokens:
                    unknown_tokens.clear()
                commands.append(f"open {best_value}")
                index += len(best_alias.split())
            else:
                unknown_tokens.append(tokens[index])
                index += 1

        if len(commands) > 1:
            # Deduplicate commands to prevent stutters from splitting into duplicates
            unique_commands = []
            for cmd in commands:
                if cmd not in unique_commands:
                    unique_commands.append(cmd)
            if len(unique_commands) > 1:
                return unique_commands
        return [text]

    def _open_target_aliases(self) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for name in self.DEFAULT_SITE_NAMES | self.saved_sites | self.search_engines | self.saved_apps:
            aliases[name] = name
        aliases.update(
            {
                "setting": "settings",
                "settings": "settings",
                "windows setting": "settings",
                "windows settings": "settings",
            }
        )
        return aliases

    def _parse_media(self, t: str) -> ParsedIntent | None:
        """Parse media-control commands (play/pause/mute/volume/next/prev).

        Rules
        -----
        * "play <something>" is intentionally NOT matched here so that
          ``_parse_browser`` can handle it as a ``media.play_song`` search on
          YouTube.  Only bare "play" / "resume" (with nothing after them) are
          treated as a media-key press.
        * "play it", "resume it", "play that", etc. (pronouns/references) are
          treated as resume commands, not song searches.
        * "pause" / "hold on" are matched only when the text is *exactly* one
          of those phrases or starts with them without extra content that looks
          like a song name.
        * "stop" / "end" are matched only as standalone words to avoid
          swallowing unrelated commands.
        * "mute" / "unmute" are matched as standalone words.
        * Volume and track-navigation phrases are matched as before.
        """

        # --- play / resume ---------------------------------------------------
        # Match bare "play" or "resume" (no trailing song/query text).
        # Also match "play it", "resume it", "play that", etc. (current track references).
        # "play despacito", "play something on youtube", etc. must fall through
        # to _parse_browser so they become media.play_song searches.
        if re.fullmatch(r"(?:play|resume)(?:\s+(?:music|song|audio))?", t):
            return ParsedIntent(name="media.play", confidence=0.9)
        
        # Match resume commands with pronouns/references (play it, resume that, etc.)
        if re.fullmatch(r"(?:play|resume)\s+(?:it|that|this|the song|the track|the music|current|same)(?:\s+(?:music|song|audio))?", t):
            return ParsedIntent(name="media.play", confidence=0.9)

        # --- pause -----------------------------------------------------------
        if re.match(r"^(pause|hold on)(?:\s+|$)", t):
            return ParsedIntent(name="media.pause", confidence=0.9)

        # --- stop ------------------------------------------------------------
        if re.match(r"^stop\s+(?:the\s+)?(?:music|song|video|playing|media)", t) or re.fullmatch(
            r"stop(?:\s+(?:music|song|audio))?",
            t,
        ):
            return ParsedIntent(name="media.stop", confidence=0.7)

        # --- mute / unmute ---------------------------------------------------
        if re.match(r"^unmute(?:\s+|$)", t):
            return ParsedIntent(name="media.unmute", confidence=0.9)
        if re.match(r"^mute(?:\s+|$)", t):
            return ParsedIntent(name="media.mute", confidence=0.9)

        # --- volume ----------------------------------------------------------
        if "volume up" in t or "increase volume" in t or re.fullmatch(r"volume up", t):
            return ParsedIntent(name="media.volume_up", confidence=0.8)
        if "volume down" in t or "decrease volume" in t or re.fullmatch(r"volume down", t):
            return ParsedIntent(name="media.volume_down", confidence=0.8)

        # --- track navigation ------------------------------------------------
        if any(phrase in t for phrase in (
            "next song", "next track", "skip song", "skip track",
            "next video", "skip video", "next music", "skip music"
        )):
            return ParsedIntent(name="media.next_track", confidence=0.8)
            
        # bare "skip" or "next" alone → next track
        if re.match(r"^(skip|next)(?:\s+|$)", t):
            return ParsedIntent(name="media.next_track", confidence=0.75)
            
        if any(phrase in t for phrase in (
            "previous song", "prev song", "previous track", "prev track", "back track",
            "previous video", "prev video", "previous music", "prev music"
        )):
            return ParsedIntent(name="media.previous_track", confidence=0.8)

        return None

    def _parse_browser(self, t: str) -> ParsedIntent | None:

        if any(phrase in t for phrase in ("open incognito", "incognito window", "private window")):
            return ParsedIntent(name="browser.open_private", confidence=0.95)

        play_match = re.match(r"play (?:my )?(.+?)(?:\s+(?:on|in) (youtube|google|amazon))?$", t)
        if play_match:
            query = play_match.group(1).strip()
            provider = play_match.group(2) or "youtube"
            if provider == "youtube":
                return ParsedIntent(
                    name="media.play_song",
                    confidence=0.95,
                    entities={"provider": provider, "query": query},
                )
            return ParsedIntent(
                name="browser.search",
                confidence=0.85,
                entities={"provider": provider, "query": query},
            )

        for provider in ("youtube", "google", "amazon"):
            query = self._extract_search_query(t, provider)
            if query:
                return ParsedIntent(
                    name="browser.search",
                    confidence=0.95,
                    entities={"provider": provider, "query": query},
                )

        if t in {"close tab", "close current tab", "close this tab", "close the tab"}:
            return ParsedIntent(name="browser.close_tab", confidence=0.95)

        match = re.match(r"close (?:the |my )?(.+?) tab$", t)
        if match:
            return ParsedIntent(
                name="browser.close_tab_by_name",
                confidence=0.9,
                entities={"name": match.group(1).strip()},
            )

        if any(phrase in t for phrase in ("reopen last closed tab", "restore closed tab")):
            return ParsedIntent(name="browser.reopen_tab", confidence=0.95)

        if t in {"go back", "back", "previous page"}:
            return ParsedIntent(name="browser.back", confidence=0.9)

        if t in {"go forward", "forward", "next page"}:
            return ParsedIntent(name="browser.forward", confidence=0.9)

        if t in {"refresh", "refresh page", "reload", "reload page"}:
            return ParsedIntent(name="browser.refresh", confidence=0.9)

        if "scroll down" in t:
            return ParsedIntent(
                name="browser.scroll",
                confidence=0.9,
                entities={"direction": "down"},
            )

        if "scroll up" in t:
            return ParsedIntent(
                name="browser.scroll",
                confidence=0.9,
                entities={"direction": "up"},
            )

        if "bookmark" in t:
            return ParsedIntent(name="browser.bookmark", confidence=0.9)

        if ("pdf" in t and "page" in t) or "save as pdf" in t:
            return ParsedIntent(name="browser.save_pdf", confidence=0.9)

        match = re.match(r"open (?:my )?(.+?) tab$", t)
        if match:
            return ParsedIntent(
                name="browser.open_tab",
                confidence=0.9,
                entities={"name": match.group(1).strip()},
            )

        match = re.match(r"open (?:my )?(.+)$", t)
        if match:
            target = match.group(1).strip()
            if (
                target in self.saved_sites
                or target in self.search_engines
                or target in self.DEFAULT_SITE_NAMES
                or self._looks_like_site(target)
            ):
                return ParsedIntent(
                    name="browser.open_site",
                    confidence=0.9,
                    entities={"target": target},
                )

        return None

    def _extract_search_query(self, t: str, provider: str) -> str | None:
        patterns = (
            rf"search (?:on |in )?{provider}(?: for)? (?P<query>.+)",
            rf"{provider} search(?: for)? (?P<query>.+)",
            rf"search (?P<query>.+) on {provider}",
        )
        for pattern in patterns:
            match = re.match(pattern, t)
            if match:
                return match.group("query").strip()
        return None

    def _parse_snippet(self, t: str) -> ParsedIntent | None:
        match = re.match(r"(?:paste|fill|enter|type) (?:my )?(.+)$", t)
        if not match:
            return None

        name = match.group(1).strip()
        if name in self.snippets:
            return ParsedIntent(
                name="clipboard.paste_snippet",
                confidence=0.95,
                entities={"name": name},
            )
        return None

    def _parse_window(self, t: str) -> ParsedIntent | None:
        if t in {"close active window", "close current window", "close window"}:
            return ParsedIntent(name="window.close_active", confidence=0.9)

        match = re.match(r"close (?:the )?(?:window|app) (?:called |named |titled )?(.+)$", t)
        if match:
            return ParsedIntent(
                name="window.close_by_title",
                confidence=0.9,
                entities={"title": match.group(1).strip()},
            )

        match = re.match(r"close (.+) window$", t)
        if match:
            return ParsedIntent(
                name="window.close_by_title",
                confidence=0.85,
                entities={"title": match.group(1).strip()},
            )

        if t in {"minimize window", "minimize active window", "minimise window", "minimise active window"}:
            return ParsedIntent(name="window.minimize_active", confidence=0.95)

        if t in {"maximize window", "maximize active window", "maximise window", "maximise active window"}:
            return ParsedIntent(name="window.maximize_active", confidence=0.95)

        if t in {"restore window", "restore active window", "restore current window"}:
            return ParsedIntent(name="window.restore_active", confidence=0.95)

        match = re.match(r"snap (?:window )?(left|right|top left|top right|bottom left|bottom right)$", t)
        if match:
            return ParsedIntent(
                name="window.snap",
                confidence=0.95,
                entities={"position": match.group(1).strip()},
            )

        if t in {"cycle windows", "switch window", "alt tab", "next window"}:
            return ParsedIntent(name="window.cycle", confidence=0.9)

        match = re.match(r"switch to (.+)$", t)
        if match:
            return ParsedIntent(
                name="window.switch_to_app",
                confidence=0.9,
                entities={"name": match.group(1).strip()},
            )

        return None

    def _parse_screenshot(self, t: str) -> ParsedIntent | None:
        if "screenshot" not in t and "screen shot" not in t:
            return None

        mode = "full"
        if "active" in t or "window" in t:
            mode = "active"
        if "selected" in t or "selection" in t or "area" in t:
            mode = "selected"

        return ParsedIntent(
            name="screenshot.capture",
            confidence=0.95,
            entities={"mode": mode},
        )

    def _parse_app(self, t: str) -> ParsedIntent | None:
        match = re.match(r"(?:open|launch|start) (?:app )?(.+)$", t)
        if match:
            name = match.group(1).strip()
            if name not in {"incognito", "private window"}:
                return ParsedIntent(
                    name="system.launch_app",
                    confidence=0.8,
                    entities={"name": name},
                )
        return None

    def _looks_like_site(self, target: str) -> bool:
        return "." in target or target.startswith(("http://", "https://"))
