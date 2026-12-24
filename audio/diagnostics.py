"""Microphone probe that tests actual PortAudio input streams."""

from __future__ import annotations


def test_microphones() -> int:
    try:
        import sounddevice as sd
    except ImportError:
        print("sounddevice is not installed in this Python environment.")
        return 1

    try:
        devices = list(sd.query_devices())
        hostapis = list(sd.query_hostapis())
    except Exception as exc:
        print(f"PortAudio could not enumerate devices: {type(exc).__name__}: {exc}")
        return 1

    try:
        default_input = sd.default.device[0]
    except Exception:
        default_input = None

    print("Jarvis microphone stream test")
    print("=============================")
    if not devices:
        print("PortAudio returned no audio devices.")
        return 1

    passed = 0
    tested = 0
    for index, device in enumerate(devices):
        try:
            max_channels = max(0, int(device.get("max_input_channels", 0)))
        except (TypeError, ValueError):
            max_channels = 0
        if max_channels < 1:
            continue

        host_index = int(device.get("hostapi", -1))
        host_name = (
            str(hostapis[host_index].get("name", "Unknown API"))
            if 0 <= host_index < len(hostapis)
            else "Unknown API"
        )
        native_rate = int(round(float(device.get("default_samplerate") or 48000)))
        rates = list(dict.fromkeys([native_rate, 48000, 44100, 16000]))
        channels = list(dict.fromkeys([1, min(2, max_channels)]))
        channels = [count for count in channels if 1 <= count <= max_channels]

        print()
        default_tag = " [default input]" if index == default_input else ""
        print(
            f"{index}: {device.get('name', 'Unknown device')} | "
            f"{host_name} | {max_channels} input channel(s){default_tag}"
        )

        device_passed = False
        errors = []
        for rate in rates:
            if rate <= 0:
                continue
            for channel_count in channels:
                tested += 1
                try:
                    extra_settings = None
                    if "wasapi" in host_name.lower():
                        try:
                            extra_settings = sd.WasapiSettings(auto_convert=True)
                        except Exception:
                            extra_settings = None
                    settings = {
                        "device": index,
                        "samplerate": rate,
                        "channels": channel_count,
                        "dtype": "float32",
                        "blocksize": 0,
                        "latency": "high",
                    }
                    if extra_settings is not None:
                        settings["extra_settings"] = extra_settings
                    with sd.InputStream(**settings) as stream:
                        stream.read(max(64, int(rate * 0.08)))
                    print(
                        f"  PASS: {rate} Hz, {channel_count} channel(s)"
                        + (" with WASAPI shared conversion" if extra_settings is not None else "")
                    )
                    device_passed = True
                    passed += 1
                    break
                except Exception as exc:
                    detail = f"{type(exc).__name__}: {exc}"
                    errors.append(f"{rate} Hz/{channel_count} ch: {detail}")
            if device_passed:
                break

        if not device_passed:
            print("  FAIL: no tested format could open and read from this device.")
            for error in errors[:4]:
                print(f"    {error[:220]}")

    print()
    print(f"Successful device probes: {passed}")
    print(f"Format attempts: {tested}")
    if passed:
        print(
            "At least one microphone accepted a real input stream. "
            "Set MIC_DEVICE in .env to its device number if Jarvis selects another input."
        )
        return 0

    print(
        "No microphone stream could be opened. This points to a Windows audio endpoint, "
        "driver, permission, device-busy, or PortAudio/backend issue—not simply a missing "
        "Python package. Check Windows microphone privacy permissions and test the device "
        "in Sound Recorder before changing Python packages."
    )
    return 1
