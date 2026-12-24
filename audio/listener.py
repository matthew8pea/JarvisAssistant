import logging
import math
import os
import sys
import threading
from abc import ABC, abstractmethod
from collections import deque
from pathlib import Path

from audio.phrases import contains_phrase, strip_phrase
from audio.vad import CommandCapture, VadConfig, rms_energy
from core.config import Config

_OWW_MODELS = {
    "hey jarvis": "hey_jarvis",
    "hey mycroft": "hey_mycroft",
    "alexa": "alexa",
}
_WAKE_FRAME = 1280


def _add_cuda_dlls() -> None:
    """Let Windows find the CUDA libraries that pip installed."""
    if not hasattr(os, "add_dll_directory"):
        return
    for root in sys.path:
        for library in ("cublas", "cudnn"):
            folder = Path(root).resolve() / "nvidia" / library / "bin"
            if folder.is_dir():
                os.add_dll_directory(str(folder))
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"


class BaseListener(ABC):
    @abstractmethod
    def wait_for_wake_word(self) -> bool:
        """Block until the wake word is heard (or return True immediately in text mode)."""
        raise NotImplementedError

    @abstractmethod
    def listen(self) -> str:
        """Capture user input and return transcribed text."""
        raise NotImplementedError


class ConsoleListener(BaseListener):
    """Text listener. Kept available when AUDIO_MODE=console."""

    def __init__(self, assistant_name: str = "Jarvis") -> None:
        self.assistant_name = assistant_name

    def wait_for_wake_word(self) -> bool:
        return True

    def listen(self) -> str:
        try:
            return input(f"\nYou -> {self.assistant_name}: ").strip()
        except EOFError:
            return "exit"


class VoiceListener(BaseListener):
    """Microphone listener.

    Wake word uses openWakeWord when the phrase has a pretrained model
    (``hey jarvis`` by default). That path stays near idle CPU. If the
    package or model cannot load, or the configured phrase has no model,
    speech-gated faster-whisper listens instead and only transcribes after
    the energy detector hears someone talk.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.logger = logging.getLogger("jarvis.listener")
        self._prefill = ""
        self._indicated = False
        self._interrupted = False
        self._follow_up = False
        self.was_follow_up = False
        self._whisper = None
        self.recording_lock = threading.Lock()  # held while a command is recorded

        # Give a precise repair command when this process uses the wrong Python
        # environment. The interpreter path matters more than the package name.
        try:
            import numpy as np
            import scipy.signal  # noqa: F401 — required dependency, used for resampling
            import sounddevice as sd
        except ModuleNotFoundError as exc:
            project_root = Path(__file__).resolve().parent.parent
            requirements = project_root / "requirements.txt"
            install = f'"{sys.executable}" -m pip install -r "{requirements}"'
            package = exc.name or "a required audio package"
            raise RuntimeError(
                f"Missing voice dependency '{package}' for interpreter {sys.executable}. "
                f"Install the project dependencies with: {install}"
            ) from exc

        self._np = np
        self._sd = sd
        self.device, self.capture_rate, self.channels, self.host_api = self._select_working_input()
        self.frame_samples = max(160, int(round(self.capture_rate * 0.08)))
        self._wake = self._load_wake_model()
        self._detector = self._load_detector()
        self.logger.info(
            "Microphone ready: device %s via %s, %s Hz, %s channel(s), frame %s samples, wake engine %s.",
            self.device,
            self.host_api,
            self.capture_rate,
            self.channels,
            self.frame_samples,
            "openwakeword" if self._wake is not None else "whisper",
        )

    def wait_for_wake_word(self) -> bool:
        if self._interrupted:
            # The wake word was already said to cut off the last reply.
            self._interrupted = False
            self._follow_up = False
            return True
        if self._follow_up:
            print(f"\n[{self.config.assistant_name}] Listening for a follow-up.", flush=True)
            self._indicated = True
            return True
        if self._wake is not None:
            heard = self._wait_openwakeword()
        else:
            heard = self._wait_whisper_phrase()
        if not heard:
            return False
        self._ready_indicator()
        self._indicated = True
        return True

    def listen(self) -> str:
        self.was_follow_up, self._follow_up = self._follow_up, False
        prefill = self._prefill.strip()
        self._prefill = ""
        if prefill:
            self.logger.info("Heard with the wake word: %s", prefill)
            self._indicated = False
            return prefill
        if not self._indicated:
            self._ready_indicator()
        self._indicated = False
        wait = self.config.follow_up_seconds if self.was_follow_up else None
        with self.recording_lock:
            audio = self._record_utterance(forever=False, start_timeout=wait)
        if audio is None or audio.size == 0:
            return ""
        text = self._transcribe(audio)
        if contains_phrase(text, self.config.wake_word):
            text = strip_phrase(text, self.config.wake_word)
        self.logger.info("Heard: %s", text or "(empty)")
        return text

    def _select_working_input(self):
        """Find and actually open a usable Windows microphone input.

        Windows WASAPI shared-mode devices often run at 48 kHz even when the
        application requests 16 kHz.  The application can resample captured
        audio itself, but WASAPI must first be allowed to open the device using
        the system mixer's format.  ``WasapiSettings(auto_convert=True)`` asks
        PortAudio to use Windows' shared-mode sample-rate/channel conversion.

        Every candidate is verified by opening, starting, and reading from a
        real stream before Jarvis reports that voice mode is ready.
        """
        try:
            devices = list(self._sd.query_devices())
            hostapis = list(self._sd.query_hostapis())
        except Exception as exc:
            raise RuntimeError(f"PortAudio could not enumerate microphone devices: {exc}") from exc

        if not devices:
            raise RuntimeError("Windows did not report any PortAudio audio devices.")

        def host_name(device):
            try:
                host_index = int(device.get("hostapi", -1))
                return str(hostapis[host_index].get("name", "Unknown host API"))
            except (IndexError, TypeError, ValueError):
                return "Unknown host API"

        def input_channels(device):
            try:
                return max(0, int(device.get("max_input_channels", 0)))
            except (TypeError, ValueError):
                return 0

        raw_device = self.config.mic_device
        requested_host = self.config.mic_host_api.strip().lower()
        default_index = None
        try:
            current_default = self._sd.default.device
            if isinstance(current_default, (tuple, list)) and current_default:
                candidate_default = int(current_default[0])
                if 0 <= candidate_default < len(devices):
                    default_index = candidate_default
        except Exception:
            pass

        if raw_device:
            if raw_device.lstrip("-").isdigit():
                index = int(raw_device)
                if index < 0 or index >= len(devices):
                    raise RuntimeError(
                        f"MIC_DEVICE={raw_device!r} is outside the available device range "
                        f"(0-{len(devices) - 1}). Run 'python main.py --list-microphones'."
                    )
                candidates = [index]
            else:
                candidates = [
                    index for index, device in enumerate(devices)
                    if raw_device.lower() in str(device.get("name", "")).lower()
                    and input_channels(device) > 0
                ]
                if not candidates:
                    raise RuntimeError(f"No input microphone matches MIC_DEVICE={raw_device!r}.")
        else:
            candidates = [index for index, device in enumerate(devices) if input_channels(device) > 0]

        candidates = [index for index in candidates if input_channels(devices[index]) > 0]
        if requested_host:
            candidates = [index for index in candidates if requested_host in host_name(devices[index]).lower()]
            if not candidates:
                raise RuntimeError(
                    f"No input device matches MIC_HOST_API={self.config.mic_host_api!r}. "
                    "Run 'python main.py --list-microphones' to see available host APIs."
                )

        if not candidates:
            raise RuntimeError(
                "No microphone input devices were found. Connect or enable a microphone, "
                "then check Windows Settings > System > Sound > Input."
            )

        def host_rank(index):
            name = host_name(devices[index]).lower()
            if "wasapi" in name:
                return 0
            if "directsound" in name:
                return 1
            if "mme" in name:
                return 2
            if "wdm-ks" in name:
                return 3
            return 4

        if not raw_device and not requested_host:
            candidates.sort(key=lambda index: (host_rank(index), index != default_index, index))

        errors = []
        preferred_rate = int(self.config.mic_sample_rate or 16000)
        for index in candidates:
            info = devices[index]
            name = str(info.get("name", f"Input {index}"))
            api = host_name(info)
            api_lower = api.lower()
            max_channels = input_channels(info)
            try:
                device_rate = int(float(info.get("default_samplerate") or 0))
            except (TypeError, ValueError):
                device_rate = 0

            # WASAPI is most reliable when opened at the Windows endpoint's
            # native mix rate. Whisper/openWakeWord resample to 16 kHz later.
            rates_to_try = (
                (device_rate, preferred_rate, 48000, 44100, 32000, 24000, 22050, 16000)
                if "wasapi" in api_lower
                else (preferred_rate, device_rate, 48000, 44100, 32000, 24000, 22050, 16000)
            )
            rates = []
            for rate in rates_to_try:
                if rate > 0 and rate not in rates:
                    rates.append(rate)

            # Try the endpoint's full declared channel layout first.  Some
            # Windows microphone arrays reject a mono open even though the
            # application can safely downmix the resulting stream to mono.
            channel_options = []
            for count in (max_channels, 2, 1):
                if 0 < count <= max_channels and count not in channel_options:
                    channel_options.append(count)

            # Shared mode is preferred.  Auto-convert lets Windows bridge the
            # app's requested rate to the Windows Sound control-panel format.
            # Exclusive mode is attempted only as a last WASAPI fallback and
            # may fail when another application owns the microphone.
            stream_modes = [("default", None)]
            if "wasapi" in api_lower:
                stream_modes = []
                wasapi_settings = getattr(self._sd, "WasapiSettings", None)
                if callable(wasapi_settings):
                    try:
                        stream_modes.append(("WASAPI shared auto-convert", wasapi_settings(auto_convert=True)))
                    except Exception as exc:
                        errors.append(f"{name} [{api}]: could not create WASAPI auto-convert settings: {exc}")
                    try:
                        stream_modes.append(("WASAPI shared", wasapi_settings()))
                    except Exception:
                        pass
                    if device_rate > 0:
                        try:
                            stream_modes.append(("WASAPI exclusive", wasapi_settings(exclusive=True)))
                        except Exception:
                            pass
                if not stream_modes:
                    stream_modes.append(("WASAPI default", None))

            for rate in rates:
                for channel_count in channel_options:
                    for mode_name, extra_settings in stream_modes:
                        try:
                            check_kwargs = {
                                "device": index,
                                "samplerate": rate,
                                "channels": channel_count,
                                "dtype": "float32",
                            }
                            if extra_settings is not None:
                                check_kwargs["extra_settings"] = extra_settings
                            self._sd.check_input_settings(**check_kwargs)

                            stream_kwargs = {
                                "samplerate": rate,
                                "channels": channel_count,
                                "dtype": "float32",
                                "blocksize": 0,
                                "latency": "high",
                                "device": index,
                            }
                            if extra_settings is not None:
                                stream_kwargs["extra_settings"] = extra_settings
                            stream = self._sd.InputStream(**stream_kwargs)
                            try:
                                stream.start()
                                stream.read(max(64, min(512, int(rate * 0.02))))
                            finally:
                                try:
                                    stream.stop()
                                except Exception:
                                    pass
                                try:
                                    stream.close()
                                except Exception:
                                    pass

                            self._stream_extra_settings = extra_settings
                            self._stream_mode = mode_name
                            self.logger.info(
                                "Selected microphone '%s' through %s (%s), %s Hz, %s channel(s).",
                                name,
                                api,
                                mode_name,
                                rate,
                                channel_count,
                            )
                            return index, rate, channel_count, api
                        except Exception as exc:
                            if len(errors) < 24:
                                errors.append(
                                    f"{name} [{api}, {mode_name}, device {index}, "
                                    f"{rate} Hz/{channel_count} ch]: {exc}"
                                )

        summary = "\n  - ".join(errors) if errors else "No compatible microphone stream could be opened."
        raise RuntimeError(
            "Windows detected microphone devices, but PortAudio could not open any of them. "
            "Check Windows Settings > Privacy & security > Microphone and enable both "
            "'Microphone access' and 'Let desktop apps access your microphone'. Then open "
            "Settings > System > Sound > Input and verify that the Microphone Array is the "
            "selected, working input. In the classic Sound control panel, Recording > "
            "Microphone Array > Properties > Advanced, try a shared default format of "
            "2 channel, 16 bit, 48000 Hz; temporarily uncheck both exclusive-mode options. "
            "Close apps that may be using the mic, such as Teams, Discord, Zoom, or browser tabs. "
            "Run 'python main.py --list-microphones' again after changing the settings. "
            "If every backend still fails, test the mic in Windows Sound Recorder: that will "
            "distinguish a Windows driver/permission problem from a Jarvis-specific problem.\n"
            f"Input attempts:\n  - {summary}"
        )

    def _load_wake_model(self):
        if self.config.wake_engine == "whisper":
            self.logger.info("WAKE_ENGINE=whisper. Skipping openWakeWord.")
            return None
        from audio.phrases import normalize_text

        model_name = _OWW_MODELS.get(normalize_text(self.config.wake_word))
        if model_name is None:
            self.logger.info(
                "No openWakeWord model for %r. Using Whisper for the wake phrase.",
                self.config.wake_word,
            )
            if self.config.wake_engine == "openwakeword":
                raise RuntimeError(
                    f"WAKE_ENGINE=openwakeword but there is no pretrained model for {self.config.wake_word!r}."
                )
            return None
        try:
            import openwakeword
            from openwakeword.model import Model
        except Exception as exc:
            if self.config.wake_engine == "openwakeword":
                raise RuntimeError(f"openwakeword is not installed: {exc}") from exc
            self.logger.warning("openwakeword is unavailable (%s). Using Whisper.", exc)
            return None
        try:
            try:
                openwakeword.utils.download_models()
            except Exception as exc:
                self.logger.info("Wake model prefetch did not finish: %s", exc)
            model = Model(wakeword_models=[model_name], inference_framework="onnx")
            self.logger.info("Wake word model loaded: %s.", model_name)
            return model
        except Exception as exc:
            if self.config.wake_engine == "openwakeword":
                raise RuntimeError(f"Could not load the wake model: {exc}") from exc
            self.logger.warning("Wake model failed (%s). Using Whisper.", exc)
            return None

    def _wait_openwakeword(self) -> bool:
        if hasattr(self._wake, "reset"):
            try:
                self._wake.reset()
            except Exception:
                self.logger.debug("Wake model reset failed.", exc_info=True)
        self.logger.info("Listening for '%s'.", self.config.wake_word)
        print(f"\n[{self.config.assistant_name}] Say '{self.config.wake_word}'.", flush=True)
        with self._open_stream() as stream:
            while True:
                mono = self._read_frame(stream)
                frame = self._wake_frame(mono)
                scores = self._wake.predict(frame)
                score = max((float(value) for value in scores.values()), default=0.0)
                if score >= self.config.wake_threshold:
                    self.logger.info("Wake word detected (score %.2f).", score)
                    return True

    def _wait_whisper_phrase(self) -> bool:
        self.logger.info("Listening for '%s' with Whisper.", self.config.wake_word)
        print(f"\n[{self.config.assistant_name}] Say '{self.config.wake_word}'.", flush=True)
        while True:
            audio = self._record_utterance(forever=True)
            if audio is None or audio.size < 1600:
                continue
            text = self._transcribe(audio)
            if not contains_phrase(text, self.config.wake_word):
                self.logger.debug("Not the wake phrase: %s", text)
                continue
            self._prefill = strip_phrase(text, self.config.wake_word)
            self.logger.info("Wake phrase detected.")
            return True

    def watch_for_interrupt(self, done, on_wake) -> None:
        """While Jarvis talks, call on_wake if the wake word is heard.

        Needs openWakeWord. Returns when done is set or the wake word fires.
        """
        if self._wake is None:
            return
        try:
            if hasattr(self._wake, "reset"):
                self._wake.reset()
            with self._open_stream() as stream:
                while not done.is_set():
                    scores = self._wake.predict(self._wake_frame(self._read_frame(stream)))
                    if max((float(v) for v in scores.values()), default=0.0) >= self.config.wake_threshold:
                        self.logger.info("Interrupted by the wake word.")
                        self._interrupted = True
                        on_wake()
                        return
        except Exception:
            self.logger.warning("Could not listen for interruptions.", exc_info=True)

    def expect_follow_up(self) -> None:
        """Take the next command without the wake word, for a few seconds."""
        self._follow_up = self.config.follow_up_seconds > 0

    def _load_detector(self):
        try:
            from audio.speech_detector import SileroDetector

            return SileroDetector()
        except Exception as exc:
            self.logger.warning("Speech detector unavailable (%s). Using loudness instead.", exc)
            return None

    def _record_utterance(self, forever: bool, start_timeout: "float | None" = None):
        vad = VadConfig(
            sample_rate=self.capture_rate,
            frame_samples=self.frame_samples,
            silence_timeout=self.config.mic_silence_timeout,
            speech_start_timeout=3600.0 if forever else (start_timeout or self.config.mic_start_timeout),
            max_command_seconds=self.config.mic_max_command_seconds,
        )
        capture = CommandCapture(vad)
        chunks: list = []
        # Audio from just before speech is detected, so soft first sounds aren't cut off.
        preroll: deque = deque(maxlen=5)
        detector = getattr(self, "_detector", None)
        if detector is not None:
            detector.reset()
        with self._open_stream() as stream:
            while True:
                mono = self._read_frame(stream)
                speech = None if detector is None else detector.is_speech(self._to_16k(mono))
                decision = capture.feed(rms_energy(mono), speech)
                if capture.started:
                    if not chunks:
                        chunks.extend(preroll)
                        preroll.clear()
                    chunks.append(mono.copy())
                else:
                    preroll.append(mono.copy())
                if decision == "false_start":
                    chunks.clear()
                elif decision == "timeout_no_speech":
                    if forever:
                        capture = CommandCapture(vad)
                        chunks.clear()
                        continue
                    self.logger.info("No speech before the start timeout.")
                    return None
                elif decision == "endpoint":
                    break
        if not chunks:
            return None
        audio = self._np.concatenate(chunks)
        return self._to_16k(audio)

    def _open_stream(self):
        return self._sd.InputStream(
            samplerate=self.capture_rate,
            channels=self.channels,
            dtype="float32",
            blocksize=0,
            latency="high",
            device=self.device,
            **({"extra_settings": self._stream_extra_settings} if self._stream_extra_settings is not None else {}),
        )

    def _read_frame(self, stream):
        frame, overflowed = stream.read(self.frame_samples)
        if overflowed:
            self.logger.debug("Microphone overflow.")
        audio = self._np.asarray(frame, dtype=self._np.float32)
        if audio.ndim > 1:
            # Whisper and openWakeWord use mono audio. Downmix stereo/multichannel
            # microphone captures instead of asking every Windows driver for mono.
            mono = audio.mean(axis=1, dtype=self._np.float32)
        else:
            mono = audio.reshape(-1)
        if mono.size < self.frame_samples:
            mono = self._np.pad(mono, (0, self.frame_samples - mono.size))
        return mono

    def _wake_frame(self, mono):
        audio = self._to_16k(mono)
        if audio.size < _WAKE_FRAME:
            audio = self._np.pad(audio, (0, _WAKE_FRAME - audio.size))
        elif audio.size > _WAKE_FRAME:
            audio = audio[:_WAKE_FRAME]
        return self._np.clip(audio * 32767.0, -32768, 32767).astype(self._np.int16)

    def _to_16k(self, audio):
        array = self._np.asarray(audio, dtype=self._np.float32).reshape(-1)
        if self.capture_rate == 16000:
            return array
        from scipy.signal import resample_poly

        divisor = math.gcd(int(self.capture_rate), 16000)
        converted = resample_poly(array, 16000 // divisor, int(self.capture_rate) // divisor)
        return self._np.asarray(converted, dtype=self._np.float32)

    def _get_whisper(self):
        if self._whisper is None:
            self.logger.info("Loading faster-whisper '%s'. The first run downloads it.", self.config.whisper_model)
            _add_cuda_dlls()
            from faster_whisper import WhisperModel

            wanted = getattr(self.config, "whisper_device", "auto")
            if wanted != "cpu":
                try:
                    model = WhisperModel(self.config.whisper_model, device="cuda", compute_type="int8_float16")
                    # Missing CUDA libraries only show up on first use, so try it now.
                    segments, _ = model.transcribe(self._np.zeros(16000, dtype=self._np.float32), language="en")
                    list(segments)
                    self._whisper = model
                    self.logger.info("Speech recognition is running on the GPU.")
                    return model
                except Exception as exc:
                    self.logger.warning("GPU speech recognition failed (%s). Using the CPU.", exc)
            self._whisper = WhisperModel(self.config.whisper_model, device="cpu", compute_type="int8")
            self.logger.info("Speech recognition is running on the CPU.")
        return self._whisper

    def _transcribe(self, audio) -> str:
        # Boost quiet microphones (at most 10x) before recognition.
        peak = float(self._np.max(self._np.abs(audio))) if audio.size else 0.0
        if 0 < peak < 0.5:
            audio = audio * min(10.0, 0.5 / peak)
        segments, _info = self._get_whisper().transcribe(
            audio,
            language="en",
            vad_filter=True,
            beam_size=5,
            # Words Whisper should expect to hear.
            initial_prompt=(
                f"{self.config.assistant_name}, open Chrome, Notepad, YouTube. "
                "Volume up, mute, set a timer, remind me."
            ),
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    def _ready_indicator(self) -> None:
        print(f"\n[{self.config.assistant_name}] Listening.", flush=True)
        self.logger.info("Ready for a command.")
        try:
            sample_rate = 16000
            timeline = self._np.linspace(0, 0.08, int(sample_rate * 0.08), endpoint=False)
            tone = (0.18 * self._np.sin(2 * self._np.pi * 880 * timeline)).astype(self._np.float32)
            self._sd.play(tone, sample_rate)
            self._sd.wait()
        except Exception as exc:
            self.logger.debug("Ready tone skipped: %s", exc)
            print("\a", end="", flush=True)
