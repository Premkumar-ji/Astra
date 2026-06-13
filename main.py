"""Jarvis Assistant entry point."""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from actions import browser
from actions import clipboard_snippets
from actions import messaging
from actions import media
from actions import system as system_actions
from core.command_parser import CommandParser, ParsedIntent

from core.assistant_memory import AssistantMemory
from core.stt import SpeechToText
from core.tts import TextToSpeech
from core.wake_word import WakeWordDetector
from utils.logger import get_logger


LOGGER = get_logger(__name__)


@dataclass(frozen=True)
class ExecutionResult:
    message: str
    should_exit: bool = False
    should_sleep: bool = False


def load_settings(project_root: Path) -> dict:
    settings_path = project_root / "config" / "settings.yaml"
    if not settings_path.exists():
        return {}

    with settings_path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def nested(settings: dict, *path: str, default=None):
    value = settings
    for part in path:
        if not isinstance(value, dict):
            return default
        value = value.get(part)
    return default if value is None else value


def optional_int(value) -> int | None:
    if value in {None, ""}:
        return None
    return int(value)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Voice-controlled Igris assistant")
    parser.add_argument("--text", action="store_true", help="Use typed commands instead of voice")
    parser.add_argument("--command", help="Run one typed command and exit")
    parser.add_argument("--once", action="store_true", help="Handle one voice command and exit")
    parser.add_argument("--no-wake", action="store_true", help="Skip the wake word for voice mode")
    parser.add_argument("--mic-index", type=int, help="Use a specific microphone device index")
    parser.add_argument("--list-mics", action="store_true", help="List microphone device names")
    parser.add_argument(
        "--listen-run",
        action="store_true",
        help="Listen once, print the transcript, execute the command, and exit",
    )
    parser.add_argument(
        "--listen-test",
        action="store_true",
        help="Print one raw speech transcript and exit without running a command",
    )
    parser.add_argument(
        "--wake-test",
        action="store_true",
        help="Print one wake-word detection result and exit without running a command",
    )
    return parser


def print_microphones() -> int:
    try:
        names = SpeechToText.microphone_names()
    except RuntimeError as exc:
        print(exc)
        return 1

    if not names:
        print("No microphones found.")
        return 1

    for index, name in enumerate(names):
        print(f"{index}: {name}")
    return 0

def execute_intent(intent, settings: dict, memory: AssistantMemory | None = None) -> ExecutionResult:
    entities = intent.entities or {}
    browser_settings = settings.get("browser", {})

    # Handle compound commands (e.g., "open youtube and notepad")
    if intent.name == "compound":
        intents = entities.get("intents", [])
        results = []
        for sub_intent in intents:
            result = execute_intent(sub_intent, settings, memory=memory)
            results.append(result.message)
        
        # Combine messages
        combined_message = " ".join(results)
        return ExecutionResult(combined_message)

    try:
        if intent.name == "structured.command":
            action = entities.get("action", {})
            action_intent = action.get("intent")
            if action_intent == "CHANGE_VOLUME":
                if action.get("value") is not None:
                    current = system_actions.set_volume_scalar(float(action["value"]))
                    return ExecutionResult(f"Volume set to {int(round(current * 100))} percent.")
                updated = system_actions.adjust_volume(
                    action.get("direction"),
                    float(action.get("step") or 0.10),
                )
                return ExecutionResult(f"Volume adjusted to {int(round(updated * 100))} percent.")

            if action_intent == "CHANGE_BRIGHTNESS":
                if action.get("value") is not None:
                    current = system_actions.set_brightness(int(action["value"]))
                    return ExecutionResult(f"Brightness set to {current} percent.")
                updated = system_actions.adjust_brightness(
                    action.get("direction"),
                    float(action.get("step") or 0.10),
                )
                return ExecutionResult(f"Brightness adjusted to {updated} percent.")

            if action_intent == "OPEN_APP":
                system_actions.launch_app(action.get("entity", ""), settings.get("apps", {}))
                return ExecutionResult(f"Opening {action.get('entity', 'app')}.")

            if action_intent == "CLOSE_APP":
                entity = (action.get("entity") or "").strip()
                if entity in {"window", "active window", "current window"}:
                    system_actions.close_active_window()
                    return ExecutionResult("Closed the active window.")
                count = system_actions.close_app(entity, settings.get("apps", {}))
                if count == 0:
                    return ExecutionResult(f"Could not find {entity}.")
                return ExecutionResult(f"Closed {count} {entity} window(s).")

            if action_intent == "WINDOW_MANAGEMENT":
                operation = action.get("value")
                if operation == "maximize":
                    system_actions.maximize_active_window()
                    return ExecutionResult("Maximized the active window.")
                if operation == "minimize":
                    system_actions.minimize_active_window()
                    return ExecutionResult("Minimized the active window.")
                if operation in {"left", "right"}:
                    side = system_actions.split_active_window(operation)
                    return ExecutionResult(f"Moved window to {side} split.")
                return ExecutionResult("I did not understand that command.")

            if action_intent == "SYSTEM_CONTROL":
                operation = system_actions.system_control(str(action.get("value")))
                return ExecutionResult(f"System control executed: {operation}.")

            return ExecutionResult("I did not understand that command.")

        if intent.name == "structured.compound":
            actions = entities.get("actions", [])
            results = []
            for action in actions:
                sub_intent = type(intent)(
                    name="structured.command",
                    confidence=intent.confidence,
                    entities={"action": action},
                )
                sub_result = execute_intent(sub_intent, settings, memory=memory)
                results.append(sub_result.message)
                if sub_result.should_exit:
                    return sub_result
            return ExecutionResult(" ".join(results))

        if intent.name == "structured.unknown":
            action = entities.get("action", {})
            return ExecutionResult(action.get("message", "Could not understand command"))

        if intent.name == "assistant.exit":
            return ExecutionResult("Goodbye.", should_exit=True)

        if intent.name == "assistant.sleep":
            return ExecutionResult("Sleeping. Say Igris when you need me again.", should_sleep=True)

        if intent.name == "assistant.help":
            return ExecutionResult(help_text())

        if intent.name == "messaging.whatsapp":
            return _start_whatsapp_workflow(
                entities.get("recipient"),
                entities.get("message"),
                memory,
            )

        if intent.name == "messaging.whatsapp_delete_last":
            return _handle_whatsapp_delete_last(entities.get("recipient"), memory)

        if intent.name == "browser.open_private":
            browser.open_private_window(browser_settings.get("private_command"))
            return ExecutionResult("Opened a private window.")

        if intent.name == "browser.open_site":
            target = entities["target"]
            browser.open_site(target, browser_settings.get("saved_sites", {}))
            return ExecutionResult(f"Opening {target}.")

        if intent.name == "browser.open_tab":
            name = entities["name"]
            browser.open_saved_tab(name, browser_settings.get("saved_tabs", {}))
            return ExecutionResult(f"Opening your {name} tab.")

        if intent.name == "browser.search":
            provider = entities["provider"]
            query = entities["query"]
            browser.search(provider, query, browser_settings.get("search_engines", {}))
            return ExecutionResult(f"Searching {provider} for {query}.")

        if intent.name == "media.play_song":
            # "play <song name>" — search YouTube and open the video directly.
            query = entities.get("query", "").strip()
            if query:
                message = browser.play_song(query)
                if memory:
                    memory.set_media_state(is_playing=True, is_paused=False, last_source="youtube")
                return ExecutionResult(message)
            # No query → fall through to bare play (media key).
            media.play()
            if memory:
                memory.set_media_state(is_playing=True, is_paused=False)
            return ExecutionResult("Resumed music.")

        if intent.name == "media.play":
            media.play()
            if memory:
                memory.set_media_state(is_playing=True, is_paused=False)
            return ExecutionResult("Resumed music.")

        if intent.name == "media.pause":
            media.pause()
            if memory:
                memory.set_media_state(is_playing=False, is_paused=True)
            return ExecutionResult("Paused music.")

        if intent.name == "media.stop":
            # Use pause() so that "play" can resume it. This matches user intent
            # for "stop" in a conversational context. A true 'stop' is less useful.
            media.pause()
            if memory:
                memory.set_media_state(is_playing=False, is_paused=True)
            return ExecutionResult("Stopped music.")

        if intent.name == "media.mute":
            media.mute()
            return ExecutionResult("Muted.")

        if intent.name == "media.unmute":
            # toggle is not universal; try mute again as best-effort
            media.mute()
            return ExecutionResult("Unmuted (best-effort).")

        if intent.name == "media.volume_up":
            media.volume_up()
            return ExecutionResult("Volume up.")

        if intent.name == "media.volume_down":
            media.volume_down()
            return ExecutionResult("Volume down.")

        if intent.name == "media.next_track":
            state = _refresh_media_state(memory)
            if not (state.get("is_playing") or state.get("is_paused")):
                return ExecutionResult("No active music session to skip.")
            media.next_track()
            return ExecutionResult("Next track.")

        if intent.name == "media.previous_track":
            media.previous_track()
            return ExecutionResult("Previous track.")


        if intent.name == "browser.close_tab":
            browser.close_current_tab()
            return ExecutionResult("Closed the current tab.")

        if intent.name == "browser.close_tab_by_name":
            name = entities["name"]
            try:
                windows = system_actions._matching_windows(name)
                if windows:
                    window = windows[0]
                    if window.isMinimized:
                        window.restore()
                    window.activate()
                    time.sleep(0.2)
                    browser.close_current_tab()
                    return ExecutionResult(f"Closed the {name} tab.")
                return ExecutionResult(f"Could not find a tab named {name}.")
            except Exception as exc:
                return ExecutionResult(f"Could not close the {name} tab: {exc}")

        if intent.name == "browser.reopen_tab":
            browser.reopen_last_closed_tab()
            return ExecutionResult("Reopened the last closed tab.")

        if intent.name == "browser.back":
            browser.history_back()
            return ExecutionResult("Going back.")

        if intent.name == "browser.forward":
            browser.history_forward()
            return ExecutionResult("Going forward.")

        if intent.name == "browser.refresh":
            browser.refresh_page()
            return ExecutionResult("Refreshed the page.")

        if intent.name == "browser.scroll":
            browser.scroll_page(
                entities.get("direction", "down"),
                amount=int(browser_settings.get("scroll_amount", 6)),
            )
            return ExecutionResult(f"Scrolling {entities.get('direction', 'down')}.")

        if intent.name == "browser.bookmark":
            browser.bookmark_current_page()
            return ExecutionResult("Bookmarked the current page.")

        if intent.name == "browser.save_pdf":
            path = browser.save_current_page_as_pdf(nested(settings, "pdf", "directory"))
            return ExecutionResult(f"Saving this page as PDF: {path}")

        if intent.name == "clipboard.paste_snippet":
            name = clipboard_snippets.paste_snippet(
                entities["name"],
                settings.get("snippets", {}),
            )
            return ExecutionResult(f"Pasted your {name}.")

        if intent.name == "system.launch_app":
            app_name = entities["name"]
            return _handle_open_app(app_name, settings, memory)

        if intent.name == "window.close_by_title":
            title = entities["title"]
            count = system_actions.close_window_by_title(title)
            return ExecutionResult(f"Closed {count} matching window(s).")

        if intent.name == "window.close_active":
            system_actions.close_active_window()
            return ExecutionResult("Closed the active window.")

        if intent.name == "window.minimize_active":
            system_actions.minimize_active_window()
            return ExecutionResult("Minimized the active window.")

        if intent.name == "window.maximize_active":
            system_actions.maximize_active_window()
            return ExecutionResult("Maximized the active window.")

        if intent.name == "window.restore_active":
            system_actions.restore_active_window()
            return ExecutionResult("Restored the active window.")

        if intent.name == "window.snap":
            position = system_actions.snap_active_window(entities["position"])
            return ExecutionResult(f"Snapped the window {position}.")

        if intent.name == "window.cycle":
            system_actions.cycle_windows()
            return ExecutionResult("Switched windows.")

        if intent.name == "window.switch_to_app":
            name = entities["name"]
            system_actions.switch_to_app(name, settings.get("apps", {}))
            return ExecutionResult(f"Switching to {name}.")

        if intent.name == "screenshot.capture":
            path = system_actions.take_screenshot(
                entities.get("mode", "full"),
                nested(settings, "screenshots", "directory"),
            )
            return ExecutionResult(f"Screenshot saved: {path}")

        return ExecutionResult("I did not understand that command.")
    except Exception as exc:
        LOGGER.exception("Command failed: %s", intent)
        return ExecutionResult(f"I could not do that: {exc}")


def help_text() -> str:
    return (
        "Try commands like: open incognito, open GitHub, search YouTube for lo-fi, "
        "close current tab, scroll down, paste email, open VS Code, snap window left, "
        "take a screenshot, sleep, or exit."
    )


def _refresh_media_state(memory: AssistantMemory | None) -> dict:
    if not memory:
        return {"is_playing": False, "is_paused": False}
    detection = system_actions.detect_media_playback()
    return memory.reconcile_media_state(detection)


def _infer_task_status(intent_name: str, message: str) -> str:
    text = (message or "").lower()
    if intent_name in {"structured.unknown", "unknown"}:
        return "failed"
    if any(marker in text for marker in ("i could not", "could not understand", "error", "failed")):
        return "failed"
    return "ok"


def _start_whatsapp_workflow(
    recipient: str | None,
    message: str | None,
    memory: AssistantMemory | None,
) -> ExecutionResult:
    if not memory:
        return ExecutionResult("I need memory enabled to manage a WhatsApp conversation safely.")

    pending = {
        "recipient_input": (recipient or "").strip(),
        "message": (message or "").strip(),
    }
    return _advance_whatsapp_workflow(pending, memory)


def _extract_whatsapp_contact_command(text: str) -> dict | None:
    raw = re.sub(r"\s+", " ", (text or "").strip())
    raw = _strip_command_leadins(raw)
    raw = _strip_whatsapp_command_prefix(raw)
    if not raw:
        return None

    command_match = re.match(
        r"^(?:send|text|message|tell)\s+(?:(?:the\s+)?message\s+)?(?:to\s+)?(?P<body>.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if not command_match:
        return None

    body = command_match.group("body").strip()
    contacts = messaging.load_contacts()
    normalized_body = _normalize_whatsapp_text(body)
    matches = []
    for contact_name in contacts:
        normalized_name = _normalize_whatsapp_text(contact_name)
        if normalized_body == normalized_name or normalized_body.startswith(f"{normalized_name} "):
            matches.append((len(normalized_name), contact_name))

    if not matches:
        return None

    _, contact_name = max(matches)
    contact_words = len(contact_name.split())
    body_words = body.split()
    message = " ".join(body_words[contact_words:]).strip()
    message = re.sub(
        r"^(?:that|saying|message|text|ki)\s+",
        "",
        message,
        flags=re.IGNORECASE,
    ).strip()
    return {
        "recipient": contact_name,
        "message": message,
        "channel": "whatsapp",
    }


def _handle_whatsapp_delete_last(
    recipient: str | None,
    memory: AssistantMemory | None = None,
) -> ExecutionResult:
    name = (recipient or "").strip()
    if not name:
        return ExecutionResult("Who should I open in WhatsApp to delete the last sent message?")

    contact, suggestions = messaging.find_contact(name)
    if not contact:
        suggestion_text = f" Similar contacts: {', '.join(suggestions)}." if suggestions else ""
        return ExecutionResult(
            f"I couldn't find a WhatsApp contact named '{name}'.{suggestion_text} "
            "Please verify the name or choose another contact."
        )

    try:
        from tools.whatsapp_delete_last_message import open_whatsapp_chat

        mode = open_whatsapp_chat(contact)
    except Exception as exc:
        return ExecutionResult(f"I could not open WhatsApp for {contact.name}: {exc}")

    if memory:
        memory.set_pending_whatsapp_message(
            {
                "kind": "delete_last",
                "stage": "delete_confirm",
                "contact_name": contact.name,
                "phone": contact.phone,
                "mode": mode,
            }
        )

    return ExecutionResult(
        f"Opened WhatsApp chat for {contact.name} using {mode}. "
        "Move your mouse over the last outgoing message you want to delete, "
        "then say yes delete it. I will only open the message menu for safety."
    )


def _handle_pending_whatsapp_delete_response(
    text: str,
    memory: AssistantMemory,
) -> ExecutionResult:
    pending = memory.get_pending_whatsapp_message() or {}
    answer = (text or "").strip()
    contact_name = str(pending.get("contact_name") or "that contact")

    if _is_negative(answer):
        memory.clear_pending_whatsapp_message()
        return ExecutionResult("Okay, I cancelled the WhatsApp delete request.")

    if not (_is_affirmative(answer) and re.search(r"\b(delete|remove|unsend|it)\b", answer.lower())):
        return ExecutionResult(
            f"Move your mouse over the last outgoing message for {contact_name}, "
            "then say yes delete it."
        )

    try:
        import pyautogui

        pyautogui.rightClick()
    except Exception as exc:
        return ExecutionResult(f"I could not open the message menu: {exc}")

    memory.clear_pending_whatsapp_message()
    return ExecutionResult(
        "I opened the message menu. Please choose Delete, then choose Delete for me "
        "or Delete for everyone in WhatsApp."
    )


def _handle_pending_whatsapp_response(
    text: str,
    memory: AssistantMemory,
) -> ExecutionResult:
    pending = memory.get_pending_whatsapp_message()
    if not pending:
        return ExecutionResult("No WhatsApp message is waiting for a reply.")
    if pending.get("kind") == "delete_last":
        return _handle_pending_whatsapp_delete_response(text, memory)

    answer = (text or "").strip()
    stage = pending.get("stage")

    if stage == "recipient":
        explicit = _extract_whatsapp_contact_command(answer)
        if explicit:
            return _start_whatsapp_workflow(
                explicit.get("recipient"),
                explicit.get("message"),
                memory,
            )
        if _is_affirmative(answer):
            return ExecutionResult("I still need a valid WhatsApp contact before I can send it.")
        if _is_negative(answer):
            memory.clear_pending_whatsapp_message()
            return ExecutionResult("Okay, I cancelled the WhatsApp message.")
        pending["recipient_input"] = answer
        return _advance_whatsapp_workflow(pending, memory)

    if stage == "message":
        if _is_negative(answer):
            memory.clear_pending_whatsapp_message()
            return ExecutionResult("Okay, I cancelled the WhatsApp message.")
        pending["message"] = answer
        return _advance_whatsapp_workflow(pending, memory)

    if stage == "confirm":
        if _is_affirmative(answer):
            contact = messaging.ContactMatch(
                name=str(pending.get("contact_name") or pending.get("recipient_input")),
                phone=pending.get("phone"),
            )
            try:
                messaging.send_whatsapp_message(contact, str(pending.get("message") or ""))
            except Exception as exc:
                return ExecutionResult(f"I could not send the WhatsApp message: {exc}")
            memory.clear_pending_whatsapp_message()
            return ExecutionResult(f"Message sent successfully to {contact.name}.")

        if _is_negative(answer):
            memory.clear_pending_whatsapp_message()
            return ExecutionResult("Okay, I cancelled the WhatsApp message.")

        return ExecutionResult("Please confirm if you would like me to send this message.")

    memory.clear_pending_whatsapp_message()
    return ExecutionResult("I lost track of that WhatsApp message, so I cancelled it.")


def _advance_whatsapp_workflow(pending: dict, memory: AssistantMemory) -> ExecutionResult:
    recipient = (pending.get("recipient_input") or "").strip()
    message = (pending.get("message") or "").strip()

    if not recipient:
        pending["stage"] = "recipient"
        memory.set_pending_whatsapp_message(pending)
        return ExecutionResult("Who would you like to send the message to?")

    contact, suggestions = messaging.find_contact(recipient)
    if not contact:
        pending["stage"] = "recipient"
        pending["recipient_input"] = ""
        if message:
            pending["message"] = message
        memory.set_pending_whatsapp_message(pending)
        suggestion_text = f" Similar contacts: {', '.join(suggestions)}." if suggestions else ""
        return ExecutionResult(
            f"I couldn't find a WhatsApp contact named '{recipient}'.{suggestion_text} "
            "Please verify the name or choose another contact."
        )

    pending["contact_name"] = contact.name
    pending["phone"] = contact.phone
    pending["recipient_input"] = contact.name

    if not message:
        pending["stage"] = "message"
        memory.set_pending_whatsapp_message(pending)
        return ExecutionResult("What message would you like to send?")

    pending["message"] = message
    pending["stage"] = "confirm"
    memory.set_pending_whatsapp_message(pending)
    return ExecutionResult(
        f"Recipient: {contact.name}\n"
        f"Message: {message}\n"
        "Please confirm if you would like me to send this message."
    )


def _is_affirmative(text: str) -> bool:
    normalized = (text or "").lower().strip()
    if normalized in {"yes", "y", "yeah", "yep", "sure", "confirm", "send", "send it", "ok", "okay"}:
        return True
    return bool(re.search(r"\b(yes|yeah|yep|sure|confirm|confirmed|send it|send|okay|ok)\b", normalized))


def _is_negative(text: str) -> bool:
    normalized = (text or "").lower().strip()
    if normalized in {"no", "n", "nope", "cancel", "stop", "don't", "do not", "discard"}:
        return True
    return bool(re.search(r"\b(no|nope|cancel|stop|discard)\b", normalized))


def _normalize_whatsapp_text(text: str) -> str:
    value = re.sub(r"[^\w\s]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", value).strip()


def _strip_command_leadins(text: str) -> str:
    cleaned = (text or "").strip()
    while True:
        updated = re.sub(
            r"^(?:ok(?:ay)?|yeah|yes|hey|hi|hello|please|kindly)\s+",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        if updated == cleaned:
            return cleaned
        cleaned = updated


def _strip_whatsapp_command_prefix(text: str) -> str:
    cleaned = (text or "").strip()
    patterns = (
        r"^open\s+(?:the\s+)?whats\s*app\s+(?:and\s+|then\s+)?",
        r"^whats\s*app\s+(?:and\s+|then\s+)?",
    )
    for pattern in patterns:
        updated = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
        if updated != cleaned:
            return updated
    return cleaned


def handle_command(
    text: str,
    parser: CommandParser,
    tts: TextToSpeech,
    settings: dict,
    memory: AssistantMemory | None = None,
) -> ExecutionResult:
    LOGGER.info("Command: %s", text)
    if memory and memory.get_pending_whatsapp_message():
        pending = memory.get_pending_whatsapp_message() or {}
        if pending.get("kind") == "delete_last":
            result = _handle_pending_whatsapp_delete_response(text, memory)
            intent_name = "messaging.whatsapp_delete_last"
        else:
            result = _handle_pending_whatsapp_response(text, memory)
            intent_name = "messaging.whatsapp"
        if memory:
            status = _infer_task_status(intent_name, result.message)
            memory.record_task(text, intent_name, status, result.message)
        LOGGER.info(result.message)
        tts.speak(result.message)
        return result

    whatsapp_entities = _extract_whatsapp_contact_command(text)
    if whatsapp_entities and (whatsapp_entities.get("recipient") or whatsapp_entities.get("message")):
        intent = ParsedIntent(
            name="messaging.whatsapp",
            confidence=0.94,
            entities=whatsapp_entities,
        )
        result = execute_intent(intent, settings, memory=memory)
        if memory:
            status = _infer_task_status(intent.name, result.message)
            memory.record_task(text, intent.name, status, result.message)
        LOGGER.info(result.message)
        tts.speak(result.message)
        return result

    intent = parser.parse(text)
    if intent.name == "messaging.whatsapp_delete_last":
        result = execute_intent(intent, settings, memory=memory)
        if memory:
            status = _infer_task_status(intent.name, result.message)
            memory.record_task(text, intent.name, status, result.message)
        LOGGER.info(result.message)
        tts.speak(result.message)
        return result

    structured_actions = parser.parse_structured_actions(text)
    if len(structured_actions) == 1:
        print(json.dumps(structured_actions[0], ensure_ascii=True))
    else:
        print(json.dumps({"actions": structured_actions}, ensure_ascii=True))
    LOGGER.info("Intent: %s", intent)
    result = execute_intent(intent, settings, memory=memory)
    if memory:
        status = _infer_task_status(intent.name, result.message)
        memory.record_task(text, intent.name, status, result.message)
    LOGGER.info(result.message)
    tts.speak(result.message)
    return result


def run_text_loop(parser: CommandParser, tts: TextToSpeech, settings: dict, memory: AssistantMemory | None = None) -> int:
    print("Igris text mode. Type a command, or 'exit' to quit.")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        result = handle_command(text, parser, tts, settings, memory=memory)
        if result.should_exit:
            return 0


def run_active_voice_session(
    stt: SpeechToText,
    parser: CommandParser,
    tts: TextToSpeech,
    settings: dict,
    memory: AssistantMemory | None = None,
    initial_command: str = "",
    once: bool = False,
) -> str:
    """Listen for commands without requiring the wake word again.

    Returns "exit" when the assistant should close, or "sleep" when it should
    return to wake-word mode.
    """
    active_settings = settings.get("active_session", {})
    silence_limit = int(active_settings.get("silence_retries_before_sleep", 0))
    silence_count = 0

    command_text = initial_command.strip()
    while True:
        if not command_text:
            command_text = stt.transcribe()

        if not command_text:
            silence_count += 1
            if silence_limit and silence_count >= silence_limit:
                tts.speak("Going quiet.")
                return "sleep"
            continue

        silence_count = 0
        print(f"Voice heard: {command_text}", flush=True)
        result = handle_command(command_text, parser, tts, settings, memory=memory)
        command_text = ""

        if once or result.should_exit:
            return "exit"
        if result.should_sleep:
            return "sleep"


def run_voice_loop(
    wake_detector: WakeWordDetector,
    stt: SpeechToText,
    parser: CommandParser,
    tts: TextToSpeech,
    settings: dict,
    memory: AssistantMemory | None = None,
    once: bool = False,
) -> int:
    wake_name = wake_detector.wake_word.title()
    LOGGER.info("Voice mode started. Say '%s' once to activate.", wake_name)

    while True:
        try:
            if wake_detector.enabled:
                LOGGER.info("Waiting for wake word: %s", wake_name)
            wake_result = wake_detector.listen()
            if wake_result.transcript:
                LOGGER.info("Wake listener heard: %s", wake_result.transcript)
            if not wake_result.detected:
                continue

            tts.stop()
            if not wake_result.command_text:
                tts.speak("Listening.")
            outcome = run_active_voice_session(
                stt,
                parser,
                tts,
                settings,
                memory=memory,
                initial_command=wake_result.command_text,
                once=once,
            )
            if outcome == "exit":
                return 0
        except KeyboardInterrupt:
            print()
            return 0
        except RuntimeError as exc:
            message = str(exc)
            LOGGER.error(message)
            tts.speak(message)
            return 1
        except Exception as exc:
            LOGGER.exception("Voice loop failed")
            tts.speak(f"Voice loop error: {exc}")
            if once:
                return 1


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    tts = None
    project_root = Path(__file__).resolve().parent
    settings = load_settings(project_root)
    memory = AssistantMemory(project_root / "data" / "assistant_memory.json")

    if args.list_mics:
        return print_microphones()

    if args.no_wake:
        settings.setdefault("wake_word", {})["enabled"] = False

    parser = CommandParser(settings)
    tts = TextToSpeech(
        engine=nested(settings, "tts", "engine", default="pyttsx3"),
        language=settings.get("language", "en-US"),
        enabled=bool(nested(settings, "tts", "enabled", default=True)),
    )
    try:
        if args.command:
            handle_command(args.command, parser, tts, settings, memory=memory)
            return 0

        if args.text:
            return run_text_loop(parser, tts, settings, memory=memory)

        # Environment overrides (so .env can control the whole bot)
        import os

        wake_settings = settings.get("wake_word", {})
        if "WAKE_WORD_ENABLED" in os.environ:
            wake_settings["enabled"] = os.environ["WAKE_WORD_ENABLED"].strip().lower() in {"1", "true", "yes", "on"}
        if "WAKE_WORD_ENGINE" in os.environ:
            wake_settings["engine"] = os.environ["WAKE_WORD_ENGINE"]
        if "WAKE_WORD_WORD" in os.environ:
            wake_settings["word"] = os.environ["WAKE_WORD_WORD"]

        speech_settings = settings.get("speech_recognition", {})

        mic_index = (
            args.mic_index
            if args.mic_index is not None
            else optional_int(speech_settings.get("microphone_device_index"))
        )
        wake_mic_value = wake_settings.get("microphone_device_index")
        wake_mic_index = mic_index if wake_mic_value in {None, ""} else optional_int(wake_mic_value)
        wake_detector = WakeWordDetector(
            engine=wake_settings.get("engine", "speech_recognition"),
            enabled=bool(wake_settings.get("enabled", True)),
            wake_word=wake_settings.get("word", "igris"),
            alternatives=wake_settings.get("alternatives", []),
            language=settings.get("language", "en-US"),
            timeout=wake_settings.get("timeout"),
            phrase_time_limit=int(wake_settings.get("phrase_time_limit", 6)),
            ambient_duration=float(wake_settings.get("ambient_duration", 0.25)),
            microphone_device_index=wake_mic_index,
            dynamic_energy_threshold=bool(wake_settings.get(
                "dynamic_energy_threshold",
                speech_settings.get("dynamic_energy_threshold", True),
            )),
            energy_threshold=optional_int(wake_settings.get(
                "energy_threshold",
                speech_settings.get("energy_threshold"),
            )),
            pause_threshold=float(wake_settings.get(
                "pause_threshold",
                speech_settings.get("pause_threshold", 0.8),
            )),
            phrase_threshold=float(wake_settings.get(
                "phrase_threshold",
                speech_settings.get("phrase_threshold", 0.3),
            )),
            non_speaking_duration=float(wake_settings.get(
                "non_speaking_duration",
                speech_settings.get("non_speaking_duration", 0.5),
            )),
            calibrate_each_time=bool(wake_settings.get(
                "calibrate_each_time",
                speech_settings.get("calibrate_each_time", False),
            )),
            calibration_energy_ratio=float(wake_settings.get(
                "calibration_energy_ratio",
                speech_settings.get("calibration_energy_ratio", 0.65),
            )),
        )
        stt = SpeechToText(
            engine=speech_settings.get("engine", "google"),
            language=settings.get("language", "en-US"),
            timeout=int(speech_settings.get("timeout", 6)),
            phrase_time_limit=int(speech_settings.get("phrase_time_limit", 10)),
            ambient_duration=float(speech_settings.get("ambient_duration", 0.4)),
            microphone_device_index=mic_index,
            dynamic_energy_threshold=bool(speech_settings.get("dynamic_energy_threshold", True)),
            energy_threshold=optional_int(speech_settings.get("energy_threshold")),
            pause_threshold=float(speech_settings.get("pause_threshold", 0.8)),
            phrase_threshold=float(speech_settings.get("phrase_threshold", 0.3)),
            non_speaking_duration=float(speech_settings.get("non_speaking_duration", 0.5)),
            calibrate_each_time=bool(speech_settings.get("calibrate_each_time", False)),
            calibration_energy_ratio=float(speech_settings.get("calibration_energy_ratio", 0.65)),
        )

        if args.listen_test:
            print(f"microphone={stt.microphone_name()}")
            print(f"energy_threshold={stt.calibrate(force=True)}")
            print(f"heard={stt.transcribe()}")
            print("diagnostic_only=true")
            print("run_command_mode=python jarvis_assistant\\main.py --mic-index 1 --no-wake --once")
            return 0

        if args.listen_run:
            print(f"microphone={stt.microphone_name()}")
            print(f"energy_threshold={stt.calibrate(force=True)}")
            command_text = stt.transcribe()
            print(f"heard={command_text}")
            if not command_text:
                print("No command heard.")
                return 1
            handle_command(command_text, parser, tts, settings, memory=memory)
            return 0

        if args.wake_test:
            print(f"microphone={stt.microphone_name()}")
            print(f"energy_threshold={wake_detector.calibrate(force=True)}")
            result = wake_detector.listen()
            print(f"detected={result.detected}")
            print(f"heard={result.transcript}")
            print(f"command={result.command_text}")
            print("diagnostic_only=true")
            print("run_command_mode=python jarvis_assistant\\main.py --mic-index 1 --once")
            return 0

        return run_voice_loop(wake_detector, stt, parser, tts, settings, memory=memory, once=args.once)
    finally:
        tts.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
