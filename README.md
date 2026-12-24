# Jarvis — local Windows voice assistant

Jarvis is a local desktop assistant. Voice input uses your microphone, faster-whisper, and an optional openWakeWord detector. Speech output uses Windows SAPI through pyttsx3. General questions are answered by Ollama running on your PC. The built-in Windows skills work without a cloud API.

**Start here:** double-click `INSTALL_AND_RUN.bat`. It uses the project virtual environment, repairs a non-portable/broken one, installs the packages into the exact Python interpreter it launches, creates `.env` when needed, runs diagnostics, and starts Jarvis. It does not overwrite an existing `.env` file.

## Install

Download `JarvisSetup.exe` from the repository's Releases page and run it. It installs Jarvis for your user, adds Python and Ollama if they are missing, and downloads the local model (several GB in total). Then open **Jarvis** from the Start menu.

The app has push to talk, chat memory, routines, folder search, weather and an optional Google Gemini mode. Web searches, weather, location and Gemini send data online; Gemini also receives screenshots when you ask about your screen while it is ticked.

To build the installer, run the **Build installer** workflow under Actions, or compile `installer/jarvis.iss` with Inno Setup.

## Requirements

- Windows 10 or Windows 11.
- Python 3.11, 3.12, or 3.13. Python 3.12 is preferred for broad package compatibility.
- Ollama for local AI answers: https://ollama.com/download
- A working microphone and Windows microphone permission for voice mode.
- Internet access for the initial Python package and speech-model downloads. After the required models are downloaded, transcription and speech output run locally.

## First-time setup

1. Install Python and Ollama.
2. Open a terminal in the Jarvis folder and run `INSTALL_AND_RUN.bat`, or use the manual steps below.
3. In another terminal, download the default model once:

```powershell
ollama pull llama3.2
```

4. Say **hey jarvis**, wait for the listening indicator/beep, then speak a command. Use `help` to hear available built-in commands.

The first voice run may download the openWakeWord model and faster-whisper `small.en` model. This can take time and requires internet access. The downloaded models are reused on later runs.

## Manual PowerShell setup

Run these commands from the project folder. They install dependencies into the project virtual environment rather than an unrelated system Python.

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
ollama pull llama3.2
python main.py
```

If Python 3.12 is not installed, use `py -3.11` or `py -3.13` when creating the virtual environment. If an existing virtual environment was copied from another computer or folder, do not copy it again; virtual environments contain absolute paths and are not portable. The launcher rebuilds it when it cannot start.

## Fixing voice startup

The `No module named 'sounddevice'` error means the Python interpreter running Jarvis cannot see the microphone package. `sounddevice` is already listed in `requirements.txt`; the usual cause is installing dependencies into a different Python environment.

From the project folder, run:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe main.py --doctor
.\venv\Scripts\python.exe main.py --list-microphones
```

Use the same `python.exe` for installing packages and starting Jarvis. The launcher does this automatically. The startup warning also prints the exact Python executable and matching install command when a dependency is missing.

Useful diagnostics:

```powershell
python main.py --doctor
python main.py --list-microphones
python main.py --console
```

If voice mode reports a PortAudio error such as `PaErrorCode -9999` or `-9996`, the package is installed but Windows may be refusing the selected audio endpoint or format. The current version tests real microphone streams before reporting voice mode as ready. For Windows WASAPI, it tries the microphone's native Windows sample rate and channel layout first, then retries using shared-mode `auto_convert` so Windows can convert between the system mix format and Jarvis's speech-recognition format. Captured audio is resampled to 16 kHz inside Jarvis.

Run `--list-microphones` to see each input device, its Windows host API, channel count, and default rate. To force a specific input, set `MIC_DEVICE` in `.env` to its listed number or a unique part of its name. To force a Windows backend, set `MIC_HOST_API=Windows WASAPI` (or another host API name shown by the diagnostic). Leave both blank for automatic selection. Check Windows Settings → Privacy & security → Microphone and enable both “Microphone access” and “Let desktop apps access your microphone”. In Settings → System → Sound → Input, select and test the Microphone Array. If it still cannot open, open the classic Sound control panel → Recording → Microphone Array → Properties → Advanced; choose a shared default format such as 2 channel, 16 bit, 48000 Hz, and temporarily uncheck both exclusive-mode options. Close apps that may be holding the microphone (Teams, Discord, Zoom, browser tabs), then test it in Windows Sound Recorder. If Windows Sound Recorder cannot record either, fix the Windows driver/permission setting before troubleshooting Jarvis further.

If `openWakeWord` cannot load, `WAKE_ENGINE=auto` falls back to speech-gated Whisper. Set `WAKE_ENGINE=whisper` to skip openWakeWord. If you only want typed input, set `AUDIO_MODE=console` in `.env` or launch with `--console`.

## Built-in capabilities

- Tell the current time, date, and day.
- Report CPU, memory, system-drive free space, battery state, and uptime.
- Open Notepad, Calculator, Chrome, File Explorer, Task Manager, Windows Settings, Control Panel, Downloads, Google, and YouTube.
- Search the web by opening a Google results page in your browser (for example, “search for weather in Pittsburgh”).
- Raise/lower/mute/unmute volume and lock the workstation.
- Answer general questions and maintain a short recent conversation history using the configured Ollama model.

Use `help` to hear the built-in command summary. App launches are allowlisted; Jarvis does not accept arbitrary shell commands or delete files.

## Configuration

Edit `.env` to change settings. Important options:

| Setting | Default | Purpose |
| --- | --- | --- |
| `AUDIO_MODE` | `voice` | `voice` or `console` |
| `WAKE_WORD` | `hey jarvis` | Phrase used to wake the assistant |
| `WAKE_ENGINE` | `auto` | `auto`, `openwakeword`, or `whisper` |
| `WAKE_THRESHOLD` | `0.5` | Wake-word confidence threshold |
| `FOLLOW_UP_SECONDS` | `6` | Listening time after a reply without the wake word; `0` turns it off |
| `KOKORO_VOICE` | `bm_george` | Neural voice; `off` uses the Windows voice |
| `WHISPER_DEVICE` | `auto` | `auto` tries the NVIDIA GPU first; `cpu` skips it |
| `WHISPER_MODEL` | `small.en` | Speech-recognition model size |
| `MIC_DEVICE` | blank | Automatic input, or a specific device number/name fragment |
| `MIC_HOST_API` | blank | Automatic Windows audio backend, or a host API name such as `Windows WASAPI` |
| `MIC_SAMPLE_RATE` | `16000` | Preferred capture rate for non-WASAPI inputs; WASAPI tries the Windows native rate first |
| `MIC_SILENCE_TIMEOUT` | `1.2` | Silence duration that ends a command |
| `MIC_MAX_COMMAND_SECONDS` | `18` | Maximum length of one command |
| `TTS_RATE` | `185` | Speech rate in words per minute |
| `TTS_VOICE` | blank | Optional part of the Windows voice name |
| `OLLAMA_MODEL` | `llama3.2` | Model name already pulled in Ollama |
| `OLLAMA_NUM_PREDICT` | `180` | Maximum generated tokens per reply |
| `OLLAMA_TIMEOUT_SECONDS` | `180` | Local model request timeout |
| `HISTORY_MESSAGES` | `12` | Recent conversation messages kept in memory |
| `DRY_RUN` | `false` | Prevents real app/media actions and skips Ollama |

## Troubleshooting Ollama

If Jarvis says Ollama is unavailable, make sure the Ollama application is running. Then check the service and pull the model:

```powershell
ollama list
ollama pull llama3.2
python main.py --doctor
```

If a different model is installed, set `OLLAMA_MODEL` to its exact name in `.env`.

## Project notes

- Do not copy the `venv` folder between computers or project locations. It contains interpreter-specific paths and compiled packages. `INSTALL_AND_RUN.bat` builds or repairs it locally.
- `.env` is local configuration and may contain secrets; do not share it publicly. The distributable project includes `.env.example`, not a copy of your private `.env`.
- Logs are written to `logs/jarvis.log` and rotated when they grow.
- The assistant does not use paid AI APIs. The `GEMINI_API_KEY` and `OPENAI_API_KEY` values are placeholders for possible future integrations only.

## Web answers

Say "search for ..." or "look up ..." and Jarvis reads the top search results (through the `ddgs` library) and summarizes them with your local model, printing the source links. It reads the result snippets, not whole pages. Say "search Google for ..." to open the browser instead. Your search words are sent to outside search engines.

## Tools

Ask in your own words and the local model can open apps and websites, search the web, control volume and playback, take screenshots, keep notes, find and open documents, and set timers. It asks for a yes before it locks the PC, closes an app, shuts down or restarts. It has no tool for running commands or deleting files.

To add your own apps, copy `apps.example.json` to `apps.json` and edit it.
