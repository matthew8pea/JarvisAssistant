import logging

from audio.listener import BaseListener, ConsoleListener
from audio.phrases import normalize_text
from audio.speaker import BaseSpeaker, ConsoleSpeaker
from brain.base import BaseBrain
from core.config import Config
from core.state import AssistantState
from skills.registry import SkillRegistry

_EXIT_WORDS = {"exit", "quit", "shutdown", "goodbye", "good bye", "stop listening"}


class JarvisAssistant:
    def __init__(
        self,
        config: Config,
        listener: BaseListener,
        speaker: BaseSpeaker,
        brain: BaseBrain,
        skills: SkillRegistry,
    ) -> None:
        self.config = config
        self.listener = listener
        self.speaker = speaker
        self.brain = brain
        self.skills = skills
        self.state = AssistantState.IDLE
        self.logger = logging.getLogger("jarvis.assistant")

    def _set_state(self, new_state: AssistantState) -> None:
        self.state = new_state
        self.logger.debug("State -> %s", new_state.name)

    def _greeting(self) -> str:
        name = self.config.assistant_name
        if self.config.audio_mode == "voice":
            return (
                f"{name} online. Say {self.config.wake_word}, then tell me what you need. "
                "Say goodbye to shut down."
            )
        return (
            f"{name} online. Type help to see commands, ask a question, or say goodbye to quit."
        )

    def _is_exit(self, text: str) -> bool:
        norm = normalize_text(text)
        name = normalize_text(self.config.assistant_name)
        stripped = " ".join(word for word in norm.split() if word != name).strip()
        return stripped in _EXIT_WORDS

    def _switch_to_console(self, reason: str) -> None:
        """Keep the assistant usable when a voice device or TTS engine fails."""
        try:
            self.speaker.stop()
        except Exception:
            self.logger.debug("Could not stop the failed voice speaker.", exc_info=True)
        self.config.audio_mode = "console"
        self.listener = ConsoleListener(self.config.assistant_name)
        self.speaker = ConsoleSpeaker(self.config.assistant_name)
        self.logger.error("Voice I/O stopped (%s). Switched to typed console mode.", reason)

    def run(self) -> None:
        self.logger.info(
            "Starting %s (dry_run=%s, audio_mode=%s)",
            self.config.assistant_name,
            self.config.dry_run,
            self.config.audio_mode,
        )

        if not self.brain.health_check():
            self.logger.warning("Brain health check failed. Continuing anyway.")

        self._set_state(AssistantState.SPEAKING)
        try:
            self.speaker.speak(self._greeting())
        except Exception as exc:
            self.logger.exception("Could not play the startup greeting: %s", exc)
            if self.config.audio_mode != "voice":
                raise
            self._switch_to_console(str(exc))
            self.speaker.speak(self._greeting())

        while self.state != AssistantState.SHUTDOWN:
            try:
                self._set_state(AssistantState.IDLE)
                if not self.listener.wait_for_wake_word():
                    continue

                self._set_state(AssistantState.LISTENING)
                user_text = self.listener.listen()
                if not user_text:
                    if self.config.audio_mode == "voice":
                        self._set_state(AssistantState.SPEAKING)
                        self.speaker.speak("I didn't catch that.")
                    continue

                if self._is_exit(user_text):
                    self._set_state(AssistantState.SPEAKING)
                    self.speaker.speak("Shutting down. Goodbye.")
                    self._set_state(AssistantState.SHUTDOWN)
                    break

                self._set_state(AssistantState.THINKING)
                skill_response = self.skills.match_and_run(user_text)
                reply = skill_response if skill_response is not None else self.brain.think(user_text)

                self._set_state(AssistantState.SPEAKING)
                self.speaker.speak(reply)

            except KeyboardInterrupt:
                self.logger.info("Keyboard interrupt received.")
                self._set_state(AssistantState.SHUTDOWN)
            except Exception as exc:
                self.logger.exception("Unhandled error in main loop: %s", exc)
                if self.config.audio_mode == "voice":
                    # A device can disappear after startup (USB headset unplugged,
                    # permission changed, or Windows switches the default input).
                    # Keep Jarvis usable instead of repeating the same audio error.
                    self._switch_to_console(str(exc))
                    self.speaker.speak(
                        "Voice input or speech output stopped working. "
                        "I switched to typed input so you can continue. Check the logs for details."
                    )
                    continue
                self._set_state(AssistantState.SPEAKING)
                self.speaker.speak("I ran into an unexpected error. Check the logs.")
