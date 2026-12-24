# Jarvis

A desktop voice assistant for Windows that runs a local model through Ollama.

## Install

Download `JarvisSetup.exe` from the Releases page and run it. It adds Python and Ollama if needed and downloads the model. From a copy of this repository, double-click `Jarvis App.bat` instead.

## Use

- Hold the talk button or **F9**, type, or tick **Wake word** and say "hey jarvis".
- Only one copy runs. Closing the window hides it in the tray; choose **Quit** there to exit.
- **Settings** picks the model, voice, microphone, hotkey, weather city and Gemini key, and tests microphones.
- **Memory**, **Routines** and **Folders** edit saved facts, custom commands and searchable folders.
- Say "remember ...", "what do you remember about me" or "forget memory item 3".

## Privacy

Chats and facts are stored unencrypted in `data/`. Web search, weather, location and the optional Gemini mode send data online. With Gemini ticked, asking about your screen uploads a screenshot.

## Development

Run `python -m pytest -q tests`. Build the installer with the **Build installer** workflow.
