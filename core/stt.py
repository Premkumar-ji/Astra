"""Speech-to-text helpers."""

from __future__ import annotations


class SpeechToText:
    def __init__(
        self,
        engine: str = "google",
        language: str = "en-US",
        timeout: int = 6,
        phrase_time_limit: int = 10,
        ambient_duration: float = 0.4,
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

    def _speech_recognition(self):
        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise RuntimeError(
                "Speech recognition needs the 'SpeechRecognition' and 'PyAudio' "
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

    def microphone_name(self) -> str:
        names = self.microphone_names()
        if self.microphone_device_index is None:
            return "system default"
        if 0 <= self.microphone_device_index < len(names):
            return names[self.microphone_device_index]
        return f"unknown microphone index {self.microphone_device_index}"

    @classmethod
    def microphone_names(cls) -> list[str]:
        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise RuntimeError(
                "Listing microphones needs the 'SpeechRecognition' and 'PyAudio' "
                "packages. Install them with: pip install -r requirements.txt"
            ) from exc
        return list(sr.Microphone.list_microphone_names())

    def transcribe(self) -> str:
        """Capture one spoken command from the microphone and transcribe it."""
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
                return ""

        engine = self.engine.lower()
        try:
            if engine in {"google", "speech_recognition", "default"}:
                return recognizer.recognize_google(audio, language=self.language).strip()
            if engine in {"sphinx", "pocketsphinx", "offline"}:
                return recognizer.recognize_sphinx(audio, language=self.language).strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            raise RuntimeError(f"Speech recognition service failed: {exc}") from exc

        raise ValueError(f"Unsupported speech recognition engine: {self.engine}")

