# Sottovoce

**English** · [Italiano](README.it.md)

![Sottovoce: from a video to Italian subtitles, edited and exported](docs/media/demo.gif)

<sub>The real app, recorded with a synthetic voice; the transcription progress is sped up. The interface is in Italian.</sub>

**Italian subtitles for your videos, made on your computer.** Sottovoce transcribes Italian speech,
translates videos in English, Spanish, French or German into Italian, lets you check every line in
an editor, and exports an `.srt` file or an **MP4 with the subtitles burned in**, ready for reels.

No file is uploaded anywhere, there is no account, and after the first setup it works offline.
Free and open source (MIT).

---

## Install

**Mac with Apple Silicon (M1 and later)** — open *Terminal* and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/macos.sh | bash
```

**Windows 10/11** — open *PowerShell* and paste:

```powershell
irm https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/windows.ps1 | iex
```

The command downloads the latest version from [Releases](https://github.com/AleFlu/Sottovoce/releases),
puts it in Applications (Mac) or in your user folder with Start menu and desktop shortcuts
(Windows), and opens it. Run it again to update.

<details>
<summary>Prefer to download the file yourself?</summary>

Download the zip for your system from [Releases](https://github.com/AleFlu/Sottovoce/releases)
and unzip it. The app is free, so it is not signed with a paid certificate, and the first time
the system asks for confirmation:

- **macOS**: open the app, close the warning, then go to **System Settings → Privacy & Security**
  and click **Open Anyway**.
- **Windows**: on the blue SmartScreen window click **More info → Run anyway**.

</details>

**Intel Mac or Linux:** build it from the source code, see [Build from source](#build-from-source).

### First run

Drop a video on the Home screen, choose the language of the video and **Film** or **Reel**, and
press **Avvia trascrizione**. The first time, the app asks before downloading the speech model it recommends
for your computer (1.5–3 GB), and the translation model if the video needs translating (about
5 GB). Both are downloaded once.

---

## What it does

**Transcribe**
- Whisper (`large-v3` and lighter models) through faster-whisper, with the timing of every word
- Detects the language from the speech, not from the intro music; videos that mix languages work too
- Noise reduction and a voice filter, so Whisper invents fewer sentences
- **Glossary** for names, brands and English terms (`iPhone`, `deploy`, `social media`…);
  **Find names** suggests the film's character names from Wikipedia, and you pick which to keep

**Translate into Italian** *(optional; ready on Apple Silicon)*
- English, Spanish, French or German → Italian, with Google's **Gemma 4** running locally
- Same timing as the original; lines too fast to read are shortened
- Interrupted? What was already translated is kept and reused

**Who is speaking** *(optional)*
- Recognises the voices, starts a new subtitle when the speaker changes and writes two short
  lines as a dialogue (`- …` / `- …`)

**Film or reel**
- **Film**: up to 2 lines of 42 characters, full punctuation
- **Reel**: one short line; **Dynamic**: 2–3 words at a time
- Reading rules: characters per second, minimum and maximum time on screen

**Edit**
- Table and Inspector with millisecond timing, unlimited undo
- Words Whisper was unsure about are highlighted; an Italian spell checker underlines typos
- Warnings in three kinds (reading speed and timing, spelling, words to listen to again), with filters above the table and ‹ › to jump between them
- The Inspector says how to fix each warning ("lengthen by 0.30 s or cut 6 characters") and shows the original line of a translated subtitle
- Video preview with the subtitles, and a waveform to zoom, scroll and scrub
- Drag a subtitle's edges, move it, or press I / O at the playhead
- Playback from 0.25× to 4×, with − / + buttons next to the speed menu

**Export**
- SRT, WebVTT, TXT, ASS, and the `.v2srt` project to keep editing later
- **MP4 with burned-in subtitles** in four styles (classic, big, outlined, word-by-word
  highlight for reels); HDR videos stay HDR
- **Export just a piece**: two handles on the bar under the video choose where it starts and ends

---

## Requirements

- **RAM:** 8 GB (16 GB recommended for the best speech model and for translation)
- **Disk:** about 2–5 GB for the app and the speech model, 5 GB more for translation
- **Internet:** only to download the models, once. The one optional exception: *Find names*
  sends the film title to Wikipedia, and nothing else

The app reads your RAM and GPU and recommends the models that fit. On an 8 GB Mac translation
takes 2–4 seconds per subtitle: close heavy apps during long translations.

**Input:** MP4, MOV, MKV, AVI, WebM, M4V · MP3, WAV, M4A, FLAC, OGG, AAC, WMA · SRT and `.v2srt`.

---

## Keyboard shortcuts

⌘ on macOS, Ctrl on Windows and Linux.

| Keys | Action |
|---|---|
| ⌘O · ⌘N | Open file · new transcription |
| Space · J / K / L | Play/pause · back 2 s (slower while playing) / pause at 1× / play (faster while playing) |
| ← / → · ⇧← / ⇧→ | ±1 s · previous / next subtitle |
| I / O | Start / end of the subtitle at the playhead |
| ⌘K · ⌘M · ⌘⇧K | Split · merge with next · delete |
| ⌘Z · ⌘⇧Z | Undo · redo |
| ⌘F · ⌘⌥F | Search · find and replace |
| ⌘S · ⌘⇧S · ⌘E | Export SRT · save project · Export tab |
| ⌘⇧L | Light/dark theme |

---

## Troubleshooting

- **Lines are missing in a film with music, crowds or whispers:** turn off **Filtro VAD**
  under **Altre impostazioni** on the Home screen. Keep it on for talking-head and noisy videos.
- **Translation is not offered (Windows, Intel Mac):** install `llama-cpp-python`
  ([instructions](https://github.com/abetlen/llama-cpp-python#installation)); without it the app
  transcribes only, and says so.
- **Something went wrong:** the log is `videosrt.log` in `~/Library/Caches/VideoSRT` (Mac),
  `%LOCALAPPDATA%\VideoSRT` (Windows) or `~/.cache/VideoSRT` (Linux). Autosaves are there too.

---

## Build from source

Needs Python 3.10+ and FFmpeg.

```bash
git clone https://github.com/AleFlu/Sottovoce.git && cd Sottovoce
packaging/macos/install.sh --run          # Mac: installs FFmpeg, Python packages, voice models, then starts
```

Windows: install [Python 3.11](https://www.python.org/downloads/) (tick *Add Python to PATH*) and
FFmpeg ([how](packaging/windows/README.md)), then run `packaging\windows\setup_windows.bat --run`.
Standalone `.app` / `.exe` builds: see [`packaging/`](packaging/README.md).

Tests and lint:

```bash
pip install -r app/requirements.txt -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
ruff check app
```

Releases are built by GitHub Actions when a `v*` tag is pushed.

---

## How it works

```
video / audio ──► FFmpeg (16 kHz audio, noise reduction) ──► voice filter (Silero VAD)
      ▼
Whisper (faster-whisper) ──► words with timing ──► subtitles laid out for reading
      ▼                                 who is speaking (sherpa-onnx, optional)
foreign language? ──► Gemma 4 (llama.cpp) translates into Italian, same timing
      ▼
editor ──► SRT / VTT / TXT / ASS / .v2srt / MP4 with subtitles (FFmpeg)
```

The full tour, in Italian: **[docs/COME-FUNZIONA.md](docs/COME-FUNZIONA.md)**.

---

## License

**MIT**: use, modify and redistribute it freely, keeping the copyright notice. Full text in
[LICENSE](LICENSE). No warranty.

| Component | License |
|---|---|
| [PySide6 / Qt](https://www.qt.io/qt-for-python) | LGPLv3 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / CTranslate2 · [Whisper](https://github.com/openai/whisper) | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) · [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT |
| [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) / llama.cpp | MIT |
| [Gemma 4](https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF) (model) | Apache 2.0 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) · voice models (pyannote, 3D-Speaker) | Apache 2.0 · MIT |
| [pyspellchecker](https://github.com/barrust/pyspellchecker) · [NumPy](https://numpy.org/) · [soundfile](https://github.com/bastibe/python-soundfile) | MIT · BSD-3-Clause |
| [IBM Plex](https://github.com/IBM/plex) (fonts) | SIL Open Font License 1.1 |
| [FFmpeg](https://ffmpeg.org/) | LGPLv2.1+ / GPLv2+ depending on the build |
| [PyInstaller](https://pyinstaller.org/) | GPLv2+ with a bootloader exception |

FFmpeg runs as a separate program and is not linked into Sottovoce, so the project's code stays
MIT. The packages on the Releases page include an FFmpeg binary (GPL build): its source code is
available at [ffmpeg.org](https://ffmpeg.org/download.html). Qt is LGPL: the full source and build
scripts are here, so the Qt libraries can be replaced.
