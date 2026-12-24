import logging
import threading
from contextlib import nullcontext

from audio.listener import BaseListener, ConsoleListener
from audio.phrases import normalize_text
from audio.speaker import BaseSpeaker, ConsoleSpeaker
from brain.base import BaseBrain
from core.config import Config
from core.state import AssistantState
from skills.registry import Skill, SkillRegistry
from skills.tools import ToolBox
from skills.timers import TimerManager, register_timer_skills

_DONE_WORDS = {"never mind", "nevermind", "thats all", "thanks", "thank you", "no thanks"}
_YES_WORDS = {"yes", "yes please", "yeah", "yep", "confirm", "do it", "yes do it", "go ahead"}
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
        self.timers = TimerManager(self._announce)
        register_timer_skills(skills, self.timers)
        self._stop_watching = lambda: None
        brain.toolbox = ToolBox(self.timers, self._confirm, dry_run=config.dry_run)
        skills.register(
            Skill(
                name="forget",
                description="Clear the recent conversation.",
                triggers=[r"forget (?:that|everything|this conversation)", r"clear (?:your )?memory", r"new conversation"],
                handler=self._forget,
            )
        )

        skills.register(
            Skill(
                name="cancel_shutdown",
                description="Cancel a waiting shutdown or restart.",
                triggers=[r"(?:cancel|abort|stop) (?:the )?(?:shutdown|shut down|restart)"],
                handler=lambda _: self.brain.toolbox.run("cancel_shutdown", {}),
            )
        )

    def _forget(self, _: str) -> str:
        self.brain.clear_memory()
        return "Okay, I've cleared our recent conversation."

    def _confirm(self, action: str) -> bool:
        """Ask before a big action. Only a clear yes counts."""
        self._stop_watching()  # free the microphone for the answer
        self.speaker.speak(f"Do you want me to {action}? Say yes to confirm.")
        expect = getattr(self.listener, "expect_follow_up", None)
        if expect is not None:
            expect()
        name = normalize_text(self.config.assistant_name)
        words = normalize_text(self.listener.listen() or "").split()
        allowed = " ".join(w for w in words if w != name) in _YES_WORDS
        if not allowed:
            self.speaker.speak("Okay, I won't.")
        return allowed

    def _announce(self, message: str) -> None:
        """Speak a timer or reminder from its background thread."""
        try:
            # Wait for any command being recorded, so the mic doesn't hear the alert.
            with getattr(self.listener, "recording_lock", None) or nullcontext():
                self.speaker.speak(message)
        except Exception:
            self.logger.exception("Could not announce: %s", message)

    def _respond(self, user_text: str) -> None:
        """Answer one request, speaking model replies as they arrive."""
        interrupted = threading.Event()
        done = threading.Event()

        def interrupt() -> None:
            interrupted.set()
            self.speaker.stop()

        watcher = None
        watch = getattr(self.listener, "watch_for_interrupt", None)
        if watch is not None:
            watcher = threading.Thread(target=watch, args=(done, interrupt), daemon=True)

        def stop_watching() -> None:
            done.set()
            if watcher is not None and watcher.is_alive():
                watcher.join(timeout=2)

        self._stop_watching = stop_watching

        spoke = False

        def say(chunk: str) -> bool:
            nonlocal spoke
            if interrupted.is_set():
                return False
            self._set_state(AssistantState.SPEAKING)
            if watcher is not None and not spoke and not done.is_set():
                watcher.start()
            spoke = True
            self.speaker.speak(chunk)
            return not interrupted.is_set()

        try:
            reply = self.skills.match_and_run(user_text)
            if reply is None:
                reply = self.brain.think(user_text, on_chunk=say)
            if not spoke:
                say(reply)
        finally:
            stop_watching()
            self._stop_watching = lambda: None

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
                follow_up = getattr(self.listener, "was_follow_up", False)
                if follow_up and normalize_text(user_text or "") in _DONE_WORDS | {""}:
                    continue  # quietly go back to waiting for the wake word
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
                try:
                    self._respond(user_text)
                except Exception as exc:
                    # A failed request shouldn't end voice mode. If speech itself
                    # is broken, the speak() below raises and the handler switches.
                    self.logger.exception("Could not answer %r: %s", user_text, exc)
                    self._set_state(AssistantState.SPEAKING)
                    self.speaker.speak("I ran into an unexpected error. Check the logs.")
                expect = getattr(self.listener, "expect_follow_up", None)
                if expect is not None:
                    expect()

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
