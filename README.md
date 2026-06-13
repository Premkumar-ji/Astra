# Astra

**Astra** is an intelligent, futuristic, and elegant voice-controlled personal assistant for Windows. It helps automate everyday computer tasks using natural voice commands and a wake word-based interaction system.

---

## Features

* 🎙️ Wake word activation (`P2`)
* 🖥️ Open applications and websites
* 🌐 Search Google, YouTube, Amazon, and more
* 📑 Browser navigation and tab management
* 🪟 Window management and multitasking
* 📸 Screenshot capture (full screen, active window, selected area)
* ⌨️ Text snippets and automation shortcuts
* 🔊 Continuous listening mode after wake word detection
* ⚡ Command-line and text-based execution modes

---

## Installation

### 1. Clone the Repository

```powershell
git clone <your-repository-url>
cd jarvis_assistant
```

### 2. Install Dependencies

```powershell
python -m pip install -r requirements.txt
```

### PyAudio Installation (Windows)

If `PyAudio` fails to install:

```powershell
python -m pip install pipwin
pipwin install pyaudio
python -m pip install -r requirements.txt
```

---

## Quick Start

Start Astra in normal voice mode:

```powershell
python main.py
```

Astra will wait for the wake word:

```text
P2
```

After activation, Astra enters an active listening session where you can issue multiple commands without repeating the wake word.

Example:

```text
P2
Open YouTube
Search Google for Python automation
Scroll down
```

To return to wake-word mode:

```text
Sleep
```

To exit Astra:

```text
Exit
```

---

## Run Modes

### Normal Voice Mode

```powershell
python main.py
```

Waits for the wake word and then enters an active session.

### Single Command Mode

```powershell
python main.py --once
```

Runs one command and exits.

### Single Command Without Wake Word

```powershell
python main.py --no-wake --once
```

### Text Input Mode

```powershell
python main.py --text
```

Enter commands directly through the terminal.

### Execute a Command Directly

```powershell
python main.py --command "open github"
```

---

## Microphone & Voice Diagnostics

### List Available Microphones

```powershell
python main.py --list-mics
```

### Test Microphone Input

```powershell
python main.py --mic-index 1 --listen-test
```

Speak a command such as:

```text
Open YouTube
```

The recognized text will be displayed for verification.

### Test Wake Word Detection

```powershell
python main.py --wake-test
```

### Listen and Execute

```powershell
python main.py --listen-run
```

This mode:

1. Listens for speech
2. Prints the recognized text
3. Parses the command
4. Executes the action
5. Exits

---

## Speech Recognition Troubleshooting

If speech recognition is not working correctly:

### Check Available Microphones

```powershell
python main.py --list-mics
```

### Test Each Device

```powershell
python main.py --mic-index <index> --listen-test
```

### Update Configuration

Edit:

```text
config/settings.yaml
```

Set the correct microphone:

```yaml
speech_recognition:
  microphone_device_index: 1
```

### Common Fixes

| Problem                | Solution                         |
| ---------------------- | -------------------------------- |
| Speech not detected    | Lower `energy_threshold`         |
| Speech cuts off early  | Increase `pause_threshold`       |
| Wrong microphone used  | Change `microphone_device_index` |
| Recognition inaccurate | Verify microphone input levels   |

Current defaults:

```yaml
dynamic_energy_threshold: false
energy_threshold: 100
microphone_device_index: 1
```

---

## Example Commands

### Web & Search

```text
P2, open GitHub
P2, open YouTube
P2, open my bank
P2, search Google for weather
P2, search YouTube for Python automation
P2, search Amazon for mechanical keyboard
```

### Browser Controls

```text
P2, open incognito
P2, open calendar tab
P2, close current tab
P2, reopen last closed tab
P2, go back
P2, refresh page
P2, bookmark this page
P2, scroll down
```

### Applications

```text
P2, open Spotify
P2, switch to VS Code
P2, close Notepad window
```

### Window Management

```text
P2, minimize window
```

### Screenshots

```text
P2, take a screenshot
P2, screenshot active window
P2, screenshot selected area
```

---

## Configuration

All customizations are managed through:

```text
config/settings.yaml
```

You can configure:

* Saved websites
* Saved browser tabs
* Application shortcuts
* Text snippets
* Screenshot locations
* Browser commands
* Voice recognition settings

> **Note:** Replace any placeholder URLs (such as example banking URLs) before using them.

---

## Future Vision

Astra is designed to evolve into a fully autonomous desktop AI assistant capable of:

* Natural language understanding
* Context-aware conversations
* Application automation
* Smart task execution
* WhatsApp and messaging integration
* Workflow automation
* Personalized desktop assistance

---

## License

This project is provided for personal and educational use. Modify and extend it as needed for your own automation workflows.

---

**Astra — An intelligent, futuristic, and elegant personal assistant for your computer.**
