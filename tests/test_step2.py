import os
import sys
import logging
from types import SimpleNamespace
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audio.phrases import contains_phrase, strip_phrase
from audio.listener import VoiceListener
from audio.vad import CommandCapture, VadConfig
from brain.ollama_brain import OllamaBrain
from brain.sanitize import sanitize_for_speech
from core.config import Config
from skills.diagnostics import register_diagnostic_skills
from skills.registry import SkillRegistry
from skills.windows_basic import (
    extract_open_target,
    media_kind,
    open_target,
    register_windows_skills,
    speak_clock,
    extract_search_query,
    search_web,
)


def _registry() -> SkillRegistry:
    registry = SkillRegistry()
    register_diagnostic_skills(registry)
    register_windows_skills(registry, dry_run=True)
    return registry


class PhraseTests(unittest.TestCase):
    def test_word_boundary_avoids_partial_words(self) -> None:
        self.assertFalse(contains_phrase("I commute at eight", "mute"))
        self.assertTrue(contains_phrase("please mute the speakers", "mute"))
        self.assertEqual(strip_phrase("hey jarvis what time is it", "hey jarvis"), "what time is it")


class SanitizeTests(unittest.TestCase):
    def test_strips_markdown(self) -> None:
        raw = "**Hello** there.\n\n# Title\n- one\n```print(1)``` [docs](https://example.com)"
        self.assertEqual(sanitize_for_speech(raw), "Hello there. Title one docs")

    def test_empty(self) -> None:
        self.assertEqual(sanitize_for_speech("   "), "")

    def test_strips_thinking_scratchpad(self) -> None:
        raw = "<think>The user wants the time in Tokyo.</think> It is about 7 AM in Tokyo."
        self.assertEqual(sanitize_for_speech(raw), "It is about 7 AM in Tokyo.")


class VadTests(unittest.TestCase):
    def _capture(self) -> CommandCapture:
        return CommandCapture(
            VadConfig(
                sample_rate=10,
                frame_samples=1,
                silence_timeout=0.3,
                min_speech_seconds=0.2,
                speech_start_timeout=0.5,
                max_command_seconds=1.0,
                min_threshold=0.02,
                energy_multiplier=1,
            )
        )

    def test_start_timeout(self) -> None:
        capture = self._capture()
        decisions = [capture.feed(0.0) for _ in range(5)]
        self.assertEqual(decisions[-1], "timeout_no_speech")

    def test_endpoint_after_silence(self) -> None:
        capture = self._capture()
        self.assertEqual(capture.feed(0.2), "speech")
        self.assertEqual(capture.feed(0.2), "speech")
        self.assertEqual(capture.feed(0.0), "continue")
        self.assertEqual(capture.feed(0.0), "continue")
        self.assertEqual(capture.feed(0.0), "endpoint")

    def test_short_blip_is_not_an_utterance(self) -> None:
        capture = self._capture()
        capture.feed(0.2)
        capture.feed(0.0)
        capture.feed(0.0)
        self.assertEqual(capture.feed(0.0), "false_start")
        self.assertFalse(capture.started)


class ConfigTests(unittest.TestCase):
    def test_voice_defaults(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            config = Config.from_env()
        self.assertFalse(config.dry_run)
        self.assertEqual(config.audio_mode, "voice")
        self.assertEqual(config.wake_word, "hey jarvis")
        self.assertEqual(config.whisper_model, "base.en")
        self.assertEqual(config.mic_silence_timeout, 1.2)
        self.assertEqual(config.mic_max_command_seconds, 18.0)
        self.assertEqual(config.history_messages, 12)
        self.assertEqual(config.tts_rate, 185)
        self.assertEqual(config.ollama_num_predict, 180)
        self.assertEqual(config.ollama_timeout_seconds, 180)
        self.assertEqual(config.mic_host_api, "")

    def test_console_override(self) -> None:
        with patch.dict(os.environ, {"AUDIO_MODE": "console", "DRY_RUN": "true"}, clear=True):
            config = Config.from_env()
        self.assertEqual(config.audio_mode, "console")
        self.assertTrue(config.dry_run)


class FakeAudioStream:
    def __init__(self, should_fail=False, channels=1):
        self.should_fail = should_fail
        self.channels = channels

    def start(self):
        if self.should_fail:
            raise RuntimeError("MME error 1")

    def read(self, frames):
        import numpy as np
        return np.zeros((frames, self.channels), dtype=np.float32), False

    def stop(self):
        return None

    def close(self):
        return None


class FakeSoundDevice:
    def __init__(self):
        self.default = SimpleNamespace(device=(0, -1))
        self.devices = [
            {"name": "MME Default Microphone", "hostapi": 0, "max_input_channels": 2, "default_samplerate": 44100},
            {"name": "USB Microphone", "hostapi": 1, "max_input_channels": 2, "default_samplerate": 48000},
        ]
        self.hostapis = [{"name": "MME"}, {"name": "Windows WASAPI"}]

    def query_devices(self):
        return self.devices

    def query_hostapis(self):
        return self.hostapis

    def check_input_settings(self, **kwargs):
        return None

    def InputStream(self, device, channels, **kwargs):
        return FakeAudioStream(should_fail=(device == 0), channels=channels)


class AudioDeviceTests(unittest.TestCase):
    def test_auto_selection_prefers_working_wasapi_over_mme_default(self):
        listener = VoiceListener.__new__(VoiceListener)
        listener.config = SimpleNamespace(mic_device="", mic_host_api="", mic_sample_rate=16000)
        listener.logger = logging.getLogger("test.listener")
        listener._sd = FakeSoundDevice()
        device, rate, channels, host_api = listener._select_working_input()
        self.assertEqual(device, 1)
        self.assertEqual(rate, 48000)
        self.assertEqual(channels, 2)
        self.assertEqual(host_api, "Windows WASAPI")

    def test_wasapi_uses_shared_mode_auto_convert_and_native_device_format(self):
        class AutoConvertSettings:
            def __init__(self, auto_convert=False, exclusive=False):
                self.auto_convert = auto_convert
                self.exclusive = exclusive

        class WasapiOnlyMicrophone(FakeSoundDevice):
            def __init__(self):
                self.default = SimpleNamespace(device=(0, -1))
                self.devices = [
                    {
                        "name": "Microphone Array (Realtek)",
                        "hostapi": 0,
                        "max_input_channels": 2,
                        "default_samplerate": 48000,
                    }
                ]
                self.hostapis = [{"name": "Windows WASAPI"}]
                self.opened = []

            def WasapiSettings(self, auto_convert=False, exclusive=False):
                return AutoConvertSettings(auto_convert=auto_convert, exclusive=exclusive)

            def check_input_settings(self, **kwargs):
                settings = kwargs.get("extra_settings")
                if kwargs["samplerate"] != 48000 and not getattr(settings, "auto_convert", False):
                    raise RuntimeError("Invalid sample rate")

            def InputStream(self, device, channels, **kwargs):
                settings = kwargs.get("extra_settings")
                self.opened.append((kwargs["samplerate"], channels, settings))
                if not getattr(settings, "auto_convert", False):
                    raise RuntimeError("Invalid device")
                return FakeAudioStream(channels=channels)

        listener = VoiceListener.__new__(VoiceListener)
        listener.config = SimpleNamespace(mic_device="", mic_host_api="", mic_sample_rate=16000)
        listener.logger = logging.getLogger("test.listener")
        listener._sd = WasapiOnlyMicrophone()
        device, rate, channels, host_api = listener._select_working_input()
        self.assertEqual(device, 0)
        self.assertEqual(rate, 48000)
        self.assertEqual(channels, 2)
        self.assertEqual(host_api, "Windows WASAPI")
        self.assertTrue(listener._stream_extra_settings.auto_convert)
        self.assertEqual(listener._stream_mode, "WASAPI shared auto-convert")
        self.assertEqual(listener._sd.opened[0][0:2], (48000, 2))

    def test_open_stream_reuses_selected_wasapi_settings(self):
        sentinel = object()

        class StreamSpy:
            def __init__(self):
                self.kwargs = None

            def InputStream(self, **kwargs):
                self.kwargs = kwargs
                return FakeAudioStream(channels=2)

        listener = VoiceListener.__new__(VoiceListener)
        listener._sd = StreamSpy()
        listener.capture_rate = 48000
        listener.channels = 2
        listener.device = 12
        listener._stream_extra_settings = sentinel
        listener._open_stream()
        self.assertIs(listener._sd.kwargs["extra_settings"], sentinel)
        self.assertEqual(listener._sd.kwargs["device"], 12)
        self.assertEqual(listener._sd.kwargs["samplerate"], 48000)

    def test_read_frame_downmixes_stereo_to_mono(self):
        import numpy as np

        class StereoStream:
            def read(self, frames):
                samples = np.array([[0.2, 0.4], [-0.2, 0.0]], dtype=np.float32)
                return samples, False

        listener = VoiceListener.__new__(VoiceListener)
        listener._np = np
        listener.frame_samples = 2
        result = listener._read_frame(StereoStream())
        self.assertEqual(result.shape, (2,))
        self.assertTrue(np.allclose(result, [0.3, -0.1]))


class SkillTests(unittest.TestCase):
    def test_longest_trigger_wins(self) -> None:
        registry = _registry()
        self.assertIn("percent", registry.match_and_run("show system stats") or "")
        self.assertIn("Running on", registry.match_and_run("run a system check") or "")

    def test_mute_does_not_match_commute(self) -> None:
        registry = _registry()
        self.assertIsNone(registry.match_and_run("I commute downtown"))
        self.assertEqual(media_kind("please unmute"), "unmute")
        self.assertEqual(media_kind("mute the volume"), "mute")

    def test_clock_wording(self) -> None:
        moment = datetime(2026, 12, 23, 15, 5)
        self.assertEqual(speak_clock("what time is it", moment), "It's 3:05 PM.")
        self.assertEqual(
            speak_clock("what time and date is it", moment),
            "It's 3:05 PM on Wednesday, December 23.",
        )
        self.assertEqual(speak_clock("what's the date", moment), "Today is Wednesday, December 23.")

    def test_open_is_allowlisted_and_does_not_use_a_shell(self) -> None:
        self.assertEqual(extract_open_target("please open the notepad"), "notepad")
        self.assertEqual(extract_open_target("open google chrome"), "google chrome")
        self.assertEqual(extract_open_target("open something weird"), "")
        with patch("skills.windows_basic.platform.system", return_value="Windows"):
            with patch("skills.windows_basic._spawn") as spawn:
                spoken = open_target("open notepad", dry_run=False)
        self.assertIn("Notepad", spoken)
        args, kwargs = spawn.call_args
        self.assertEqual(args[0], ["notepad.exe"])
        self.assertFalse(kwargs.get("shell", False))

    def test_dry_run_does_not_launch(self) -> None:
        with patch("skills.windows_basic._spawn") as spawn:
            spoken = open_target("open calculator", dry_run=True)
        spawn.assert_not_called()
        self.assertIn("Dry run", spoken)

    def test_new_windows_targets_are_allowlisted(self) -> None:
        self.assertEqual(extract_open_target("please open task manager"), "task manager")
        self.assertEqual(extract_open_target("open windows settings"), "windows settings")
        self.assertEqual(extract_open_target("open browser"), "browser")
        self.assertEqual(open_target("open file explorer", dry_run=True), "Dry run. I would open File Explorer.")

    def test_help_and_web_search_commands(self) -> None:
        registry = _registry()
        help_text = registry.match_and_run("what can you do")
        self.assertIn("search the web", help_text or "")
        self.assertIn("Task Manager", help_text or "")
        self.assertEqual(extract_search_query("Search the web for local weather!"), "local weather")
        self.assertEqual(extract_search_query("Can you search for local traffic"), "local traffic")
        self.assertEqual(extract_search_query("please search later"), "")

    def test_search_opens_encoded_query(self) -> None:
        with patch("skills.windows_basic.webbrowser.open") as open_browser:
            reply = search_web("search for cats and dogs")
        self.assertIn("cats and dogs", reply)
        opened_url = open_browser.call_args.args[0]
        self.assertIn("cats+and+dogs", opened_url)


class BrainTests(unittest.TestCase):
    def test_dry_run_short_circuits(self) -> None:
        brain = OllamaBrain("http://127.0.0.1:11434", "llama3.2", dry_run=True)
        self.assertIn("Dry run", brain.think("hello"))

    def test_history_is_trimmed_by_complete_turns(self) -> None:
        brain = OllamaBrain("http://127.0.0.1:11434", "llama3.2", history_messages=5)
        for index in range(6):
            brain._remember("user", f"question {index}")
            brain._remember("assistant", f"answer {index}")
        self.assertEqual(len(brain._history), 4)
        self.assertEqual(brain._history[0]["content"], "question 4")
        self.assertEqual(brain._history[1]["content"], "answer 4")

    def test_live_reply_is_spoken_and_remembered(self) -> None:
        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {"message": {"content": "**Hello** there.\n- item one"}}

        brain = OllamaBrain("http://127.0.0.1:11434", "llama3.2", dry_run=False, history_messages=4)
        with patch("brain.ollama_brain.requests.post", return_value=FakeResponse()) as post:
            reply = brain.think("hi")
        self.assertEqual(reply, "Hello there. item one")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["messages"][-1]["content"], "hi")
        self.assertIs(payload["think"], False)
        self.assertNotIn("*", reply)
        self.assertEqual(brain._history[-1]["content"], reply)


if __name__ == "__main__":
    unittest.main()
