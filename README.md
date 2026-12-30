# Jarvis

A voice assistant for Windows that runs a local AI model through Ollama, with a companion Android app. Made by Cousin Crew Studios.

> [!IMPORTANT]
> **Disclaimer:** This is an unofficial fan project. It is not affiliated with, endorsed by or sponsored by Marvel, Disney, Google, Microsoft or Ollama. "J.A.R.V.I.S." and related characters belong to Marvel. All other product names and trademarks belong to their respective owners.

## Features

- Talk or type: hold the talk button or **F9**, or turn on the "hey jarvis" wake word
- Open and close apps, control volume and media, find files, lock or shut down the PC
- Web search, weather and questions about attached files or your screen
- Saved memory, custom routines and searchable folders
- Optional Gemini mode, phone-to-PC control and sync through a private GitHub repo

## Install

### Windows

Download `JarvisSetup.exe` from [Releases](https://github.com/matthew8pea/JarvisAssistant/releases) and run it. It adds Python and Ollama if needed and downloads the model.

From a copy of this repository, run `INSTALL_AND_RUN.bat` once, then use `Jarvis App.bat`.

### Android

Download `Jarvis.apk` from [Releases](https://github.com/matthew8pea/JarvisAssistant/releases). It requires Android 14 or newer and a Gemini API key.

## Use

- Only one copy runs. Closing the window hides it in the tray; choose **Quit** there to exit.
- **Settings** picks the model, voice, microphone, hotkey, weather city, phone password, sync and Gemini options.
- **Memory**, **Routines** and **Folders** edit saved facts, custom commands and searchable folders.
- Say "remember ...", "what do you remember about me" or "forget memory item 3".

### Connect your phone

1. On the PC, set a **Phone password** in Settings. The PC address is shown beside it.
2. In the Android app, enter that address and password.

Use this only on a network you trust, because the connection is not encrypted. Leave the password blank to turn it off.

## Privacy

Chats and facts are stored unencrypted in `data/`. Web search, weather, location, sync and Gemini send data online. With Gemini turned on, asking about your screen uploads a screenshot.

## Development

Run `python -m pytest -q tests`. GitHub Actions builds the Windows installer and Android APK.