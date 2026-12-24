"""Start the microphone and voice. Without them the app still takes typing."""
import logging


def create_audio(config):
    """Return (listener, speaker), or (None, None) if voice can't start."""
    logger = logging.getLogger("jarvis")
    if config.audio_mode != "voice":
        return None, None
    try:
        from audio.listener import VoiceListener

        listener = VoiceListener(config)
        if config.kokoro_voice.lower() != "off":
            try:
                from audio.kokoro_voice import KokoroSpeaker

                return listener, KokoroSpeaker(config.kokoro_voice, config.assistant_name, config.tts_rate)
            except Exception as exc:
                logger.warning("Kokoro voice unavailable (%s). Using the Windows voice.", exc)
        from audio.speaker import Pyttsx3Speaker

        return listener, Pyttsx3Speaker(assistant_name=config.assistant_name, rate=config.tts_rate,
                                        voice_contains=config.tts_voice)
    except Exception as exc:
        logger.error("Voice could not start: %s", exc)
        return None, None
