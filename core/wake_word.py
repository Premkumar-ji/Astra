"""Wake-word detection helpers."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class WakeWordResult:
    detected: bool
    transcript: str = ""
    command_text: str = ""


class WakeWordDetector:
    def __init__(
        self,
        engine: str = "speech_recognition",
        enabled: bool = True,
        wake_word: str = "p2",
        alternatives: Iterable[str] | None = None,
        language: str = "en-US",
        timeout: int | None = None,
        phrase_time_limit: int = 6,
        ambient_duration: float = 0.25,
        microphone_device_index: int | None = None,
        dynamic_energy_threshold: bool = True,
        energy_threshold: int | None = None,
        pause_threshold: float = 0.8,
        phrase_threshold: float = 0.3,
        non_speaking_duration: float = 0.5,
        calibrate_each_time: bool = False,
        calibration_energy_ratio: float = 0.65,
    ):
        self.engine = engine
        self.enabled = enabled
        self.wake_word = wake_word.lower().strip()
        default_alternatives = (
            "p two",
            "ptwo",
            "p to",
            "p tu",
            "hey p2",
            "hey p two",
            "pee two",
            "be two",
            "b2",
        )
        configured = tuple(word.lower().strip() for word in (alternatives or ()) if word.strip())
        self.alternatives = tuple(dict.fromkeys((*configured, *default_alternatives)))
        self.language = language
        self.timeout = timeout
        self.phrase_time_limit = phrase_time_limit
        self.ambient_duration = ambient_duration
        self.microphone_device_index = microphone_device_index
        self.dynamic_energy_threshold = dynamic_energy_threshold
        self.energy_threshold = energy_threshold
        self.pause_threshold = pause_threshold
        self.phrase_threshold = phrase_threshold
        self.non_speaking_duration = non_speaking_duration
        self.calibrate_each_time = calibrate_each_time
        self.calibration_energy_ratio = calibration_energy_ratio
        self._recognizer = None
        self._calibrated = False

    @property
    def accepted_words(self) -> tuple[str, ...]:
        return (self.wake_word, *self.alternatives)

    def _speech_recognition(self):
        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise RuntimeError(
                "Wake-word listening needs the 'SpeechRecognition' and 'PyAudio' "
                "packages. Install them with: pip install -r requirements.txt"
            ) from exc
        return sr

    def _get_recognizer(self):
        if self._recognizer is None:
            sr = self._speech_recognition()
            self._recognizer = sr.Recognizer()
            self._recognizer.dynamic_energy_threshold = self.dynamic_energy_threshold
            if self.energy_threshold is not None:
                self._recognizer.energy_threshold = self.energy_threshold
            self._recognizer.pause_threshold = self.pause_threshold
            self._recognizer.phrase_threshold = self.phrase_threshold
            self._recognizer.non_speaking_duration = self.non_speaking_duration
        return self._recognizer

    def _microphone(self):
        sr = self._speech_recognition()
        return sr.Microphone(device_index=self.microphone_device_index)

    def _calibrate_source(self, source) -> int:
        recognizer = self._get_recognizer()
        if self.energy_threshold is None:
            recognizer.adjust_for_ambient_noise(source, duration=self.ambient_duration)
            recognizer.energy_threshold = max(
                1,
                int(recognizer.energy_threshold * self.calibration_energy_ratio),
            )
        else:
            recognizer.energy_threshold = self.energy_threshold
        self._calibrated = True
        return int(recognizer.energy_threshold)

    def calibrate(self, force: bool = False) -> int:
        """Calibrate the recognizer against room noise and return energy threshold."""
        recognizer = self._get_recognizer()
        if self._calibrated and not force:
            return int(recognizer.energy_threshold)

        with self._microphone() as source:
            return self._calibrate_source(source)

    def listen_for_wake_word(self) -> bool:
        """Block until wake word is detected.

        Returns:
            True if wake word detected, otherwise False.
        """
        return self.listen().detected

    def listen(self) -> WakeWordResult:
        """Listen for the wake word and preserve any command said after it."""
        if not self.enabled:
            return WakeWordResult(detected=True)

        sr = self._speech_recognition()
        recognizer = self._get_recognizer()

        with self._microphone() as source:
            if self.calibrate_each_time or not self._calibrated:
                self._calibrate_source(source)
            try:
                audio = recognizer.listen(
                    source,
                    timeout=self.timeout,
                    phrase_time_limit=self.phrase_time_limit,
                )
            except sr.WaitTimeoutError:
                return WakeWordResult(detected=False)

        try:
            heard = recognizer.recognize_google(audio, language=self.language).lower()
        except sr.UnknownValueError:
            return WakeWordResult(detected=False)
        except sr.RequestError as exc:
            raise RuntimeError(f"Wake-word recognition service failed: {exc}") from exc

        command_text = self.extract_command(heard)
        return WakeWordResult(
            detected=command_text is not None,
            transcript=heard,
            command_text=command_text or "",
        )

    def extract_command(self, transcript: str) -> str | None:
        """Return words after the wake word, or None if no wake word is present."""
        heard = self._normalize(transcript)
        if not heard:
            return None

        for word in sorted(self.accepted_words, key=len, reverse=True):
            pattern = rf"\b{re.escape(self._normalize(word))}\b"
            match = re.search(pattern, heard)
            if match:
                return heard[match.end() :].strip()

        tokens = heard.split()
        for index, token in enumerate(tokens[:4]):
            if self._looks_like_wake_token(token):
                return " ".join(tokens[index + 1 :]).strip()

        return None

    def _looks_like_wake_token(self, token: str) -> bool:
        wake_tokens = {piece for word in self.accepted_words for piece in self._normalize(word).split()}
        return any(SequenceMatcher(None, token, wake_token).ratio() >= 0.75 for wake_token in wake_tokens)

    def _normalize(self, text: str) -> str:
        cleaned = (text or "").lower().strip()
        cleaned = re.sub(r"[^\w\s]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

