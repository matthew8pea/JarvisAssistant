"""Jarvis entry point, startup diagnostics, and audio-mode selection."""

import argparse
import importlib.util
import logging
import platform
import sys
from pathlib import Path

from audio.diagnostics import test_microphones
from brain.persistent_ollama import PersistentOllamaBrain
from core.assistant import JarvisAssistant
from core.config import Config
from core.logger import setup_logger
from skills.diagnostics import register_diagnostic_skills
from skills.memory import register_memory_skills
from skills.registry import SkillRegistry
from skills.windows_basic import register_windows_skills

BASE_DIR = Path(__file__).resolve().parent
VOICE_PACKAGES = {
    "sounddevice": "sounddevice",
    "numpy": "numpy",
    "scipy": "scipy",
    "faster_whisper": "faster-whisper",
    "openwakeword": "openwakeword",
    "pyttsx3": "pyttsx3",
}


def create_audio(config: Config):
    """Build the listener and speaker. Voice failures fall back to the console."""
    logger = logging.getLogger("jarvis")
    if config.audio_mode == "voice":
        try:
            from audio.listener import VoiceListener
            from audio.speaker import Pyttsx3Speaker

            # Validate the microphone first so a missing audio package/device
            # does not leave an otherwise-unused speech worker running.
            listener = VoiceListener(config)
            speaker = None
            if config.kokoro_voice.lower() != "off":
                try:
                    from audio.kokoro_voice import KokoroSpeaker

                    speaker = KokoroSpeaker(config.kokoro_voice, config.assistant_name, config.tts_rate)
                except Exception as exc:
                    logger.warning("Kokoro voice unavailable (%s). Using the Windows voice.", exc)
            if speaker is None:
                speaker = Pyttsx3Speaker(
                    assistant_name=config.assistant_name,
                    rate=config.tts_rate,
                    voice_contains=config.tts_voice,
                )
            return listener, speaker
        except Exception as exc:
            install_command = f'"{sys.executable}" -m pip install -r "{BASE_DIR / "requirements.txt"}"'
            logger.error(
                "Voice mode could not start: %s.\n"
                "Jarvis is running with Python: %s\n"
                "To repair the voice dependencies, run:\n  %s\n"
                "Or launch INSTALL_AND_RUN.bat from the Jarvis folder. "
                "Falling back to typed console mode for this run.",
                exc,
                sys.executable,
                install_command,
            )
            config.audio_mode = "console"

    from audio.listener import ConsoleListener
    from audio.speaker import ConsoleSpeaker

    return (
        ConsoleListener(assistant_name=config.assistant_name),
        ConsoleSpeaker(assistant_name=config.assistant_name),
    )


def _list_microphones() -> int:
    """Print audio input devices using the same interpreter as this process."""
    try:
        import sounddevice as sd
    except ImportError:
        print("sounddevice is not installed in this Python environment.")
        print(f'Run: "{sys.executable}" -m pip install sounddevice')
        return 1

    try:
        devices = sd.query_devices()
    except Exception as exc:
        print(f"Could not query audio devices: {exc}")
        return 1

    found = False
    try:
        hostapis = list(sd.query_hostapis())
        default_device = sd.default.device[0]
    except Exception:
        hostapis = []
        default_device = None
    print("Available microphone inputs:")
    for index, device in enumerate(devices):
        channels = int(device.get("max_input_channels", 0))
        if channels > 0:
            found = True
            host_index = int(device.get("hostapi", -1))
            host_name = (
                hostapis[host_index].get("name", "Unknown API")
                if 0 <= host_index < len(hostapis)
                else "Unknown API"
            )
            default = " (PortAudio default)" if index == default_device else ""
            print(
                f"  {index}: {device.get('name', 'Unknown device')} "
                f"| API: {host_name} | {channels} input channel(s) "
                f"| default rate: {device.get('default_samplerate', 'unknown')} Hz{default}"
            )
    if not found:
        print("No microphone input devices were detected.")
        return 1
    print("\nJarvis automatically tests inputs and prefers Windows WASAPI, then DirectSound.")
    print("To force one input, set MIC_DEVICE in .env to its number or a name fragment.")
    print("To force an API, set MIC_HOST_API to part of its name, such as Windows WASAPI.")
    return 0


def _doctor(config: Config) -> int:
    """Show dependency, interpreter, audio, and Ollama diagnostics."""
    print("Jarvis diagnostics")
    print("------------------")
    print(f"Python:       {sys.version.split()[0]}")
    print(f"Interpreter:  {sys.executable}")
    print(f"Platform:     {platform.platform()}")
    print(f"Project:      {BASE_DIR}")
    print(f"Audio mode:   {config.audio_mode}")
    print(f"Wake word:    {config.wake_word}")
    print(f"Ollama model: {config.ollama_model}")
    print("\nPython packages:")

    missing = []
    for module, distribution in VOICE_PACKAGES.items():
        available = importlib.util.find_spec(module) is not None
        state = "installed" if available else "MISSING"
        print(f"  {distribution:<18} {state}")
        if not available and module not in {"openwakeword"}:
            missing.append(distribution)

    if missing:
        print("\nRequired packages are missing from this interpreter:")
        print(f'  "{sys.executable}" -m pip install -r "{BASE_DIR / "requirements.txt"}"')
    else:
        print("\nCore voice dependencies are present.")

    if importlib.util.find_spec("sounddevice") is not None:
        try:
            import sounddevice as sd

            default_input = sd.query_devices(kind="input")
            print(
                "Microphone:   detected "
                f"{default_input.get('name', 'default input')} "
                f"({default_input.get('max_input_channels', 0)} input channels)"
            )
        except Exception as exc:
            print(f"Microphone:   not ready ({exc})")
    else:
        print("Microphone:   unavailable until sounddevice is installed.")

    try:
        import requests

        response = requests.get(f"{config.ollama_base_url}/api/tags", timeout=3)
        if response.ok:
            data = response.json()
            names = [str(item.get("name", "")) for item in data.get("models", [])]
            print(f"Ollama:       reachable at {config.ollama_base_url}")
            if config.ollama_model in names or any(
                name.split(":", 1)[0] == config.ollama_model.split(":", 1)[0] for name in names
            ):
                print(f"Model:        {config.ollama_model} is available")
            else:
                print(f"Model:        {config.ollama_model} is not listed")
                print(f"Pull it with: ollama pull {config.ollama_model}")
        else:
            print(f"Ollama:       HTTP {response.status_code} from {config.ollama_base_url}")
    except Exception as exc:
        print(f"Ollama:       not reachable ({exc})")
        print("Start the Ollama application, then run this diagnostic again.")

    return 1 if missing else 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Jarvis local Windows assistant",
        epilog=(
            "Examples: python main.py --doctor | python main.py --list-microphones | "
            "python main.py --test-microphones | python main.py --console"
        ),
    )
    parser.add_argument("--doctor", action="store_true", help="check Python packages and Ollama")
    parser.add_argument("--list-microphones", action="store_true", help="show detected microphone inputs")
    parser.add_argument(
        "--test-microphones",
        action="store_true",
        help="open and read from microphone inputs to test PortAudio",
    )
    parser.add_argument("--console", action="store_true", help="force typed input for this run")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    config = Config.load()
    if args.console:
        config.audio_mode = "console"
    setup_logger(level=config.log_level)

    if args.doctor:
        raise SystemExit(_doctor(config))
    if args.list_microphones:
        raise SystemExit(_list_microphones())
    if args.test_microphones:
        raise SystemExit(test_microphones())

    listener, speaker = create_audio(config)
    brain = PersistentOllamaBrain(
        base_url=config.ollama_base_url,
        model=config.ollama_model,
        assistant_name=config.assistant_name,
        dry_run=config.dry_run,
        history_messages=config.history_messages,
        num_predict=config.ollama_num_predict,
        timeout_seconds=config.ollama_timeout_seconds,
        num_ctx=config.ollama_num_ctx,
        base_dir=BASE_DIR,
    )

    skills = SkillRegistry()
    register_diagnostic_skills(skills)
    register_windows_skills(skills, dry_run=config.dry_run)
    register_memory_skills(skills, brain.memory_store)

    assistant = JarvisAssistant(
        config=config,
        listener=listener,
        speaker=speaker,
        brain=brain,
        skills=skills,
    )
    assistant.run()


if __name__ == "__main__":
    main()
