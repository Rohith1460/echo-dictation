<p align="center"><a href="https://tryecho.pages.dev/"><img src="media/banner.png" alt="Echo: say it messy, get it clean. Voice typing for Windows." width="100%"></a></p>

<p align="center">
<a href="https://tryecho.pages.dev/"><b>Website</b></a> &nbsp;·&nbsp;
<a href="https://tryecho.pages.dev/download/Echo-Setup.exe"><b>Download for Windows</b></a> &nbsp;·&nbsp;
<a href="#how-it-works">How it works</a> &nbsp;·&nbsp;
<a href="#run-from-source">Run from source</a> &nbsp;·&nbsp;
<a href="#train-your-own-cleanup-model">Train your own</a>
</p>

## What is Echo?

Echo is voice typing for Windows. Put your cursor anywhere, hold **Win + Alt**, talk the way you normally talk, and let go. Echo types what you meant: punctuated, capitalised, and without the ums, repeats and false starts. Your voice is turned into text on your own PC, and no account is needed.

| You say | Echo types |
|---|---|
| um so we meet at two actually three tomorrow | We meet at 3 tomorrow. |
| can you uh send me the the file today question mark | Can you send me the file today? |

<sub>Examples from the ready-made app, which includes a trained cleanup model.</sub>

## Tested examples

Run through the ready-made app's cleanup at the *Full* level on 11 December 2026.

| Said | Typed |
|---|---|
| um so we meet at two actually three tomorrow | We meet at 3 tomorrow. |
| can you uh send me the the file today question mark | Can you send me the file today? |
| i think we need um six no seven chairs for the room | I think we need 7 chairs for the room. |
| so basically the the build passed but dont merge it yet | The build passed but don't merge it yet. |
| send it to the design team i mean the marketing team by friday | Send it to the marketing team by Friday. |
| new line first call the bank comma then book the tickets period | First, call the bank, then book the tickets. |

## Screenshots

<table>
<tr>
<td width="50%"><img src="media/home.png" alt="Echo home screen with dictation history"></td>
<td width="50%"><img src="media/tryit.png" alt="Try it screen turning spoken text into a clean sentence"></td>
</tr>
<tr>
<td align="center"><sub><b>Home</b>: your past dictations, searchable</sub></td>
<td align="center"><sub><b>Try it</b>: see exactly what cleanup changes</sub></td>
</tr>
<tr>
<td><img src="media/settings.png" alt="Settings window with the shortcut"></td>
<td><img src="media/models.png" alt="Speech model settings"></td>
</tr>
<tr>
<td align="center"><sub><b>Settings</b>: choose your own shortcut</sub></td>
<td align="center"><sub><b>Speech models</b>: download, switch, or test your PC</sub></td>
</tr>
</table>

<p align="center"><img src="media/notetaker.png" alt="Notetaker home with two saved notes" width="100%"><br>
<sub><b>Notetaker</b>, in the ready-made app: record a meeting, lecture or call and keep the notes on your PC</sub></p>

<p align="center"><img src="media/pill.png" alt="The floating pill while listening, working and done"><br>
<sub>A small floating pill shows what Echo is doing: listening, working, inserted.</sub></p>

## Features

**Typing**
- **Works in the app you are using.** Text is inserted where your cursor is. If you switch windows while talking, Echo copies the text instead, so it never lands in the wrong place.
- **Cleanup you control.** *Off* keeps your words as heard, *Light* tidies with rules, *Full* also fixes corrections such as "two, actually three".
- **Meaning check.** An edit that would change a number, a name or a "not" is rejected and your own words are kept.
- **Personal dictionary.** Teach Echo names and terms it gets wrong.

**Your voice and your PC**
- **Open local speech models.** Pick a smaller one for speed or a larger one for accuracy, and let *Test my PC* recommend one.
- **Or your own service.** Point Echo at a compatible server with your API key, including one on another computer in your network.
- **Voice focus.** Optional noise reduction, and "only my voice" to ignore other speakers when you are quiet.

**Notetaker** (ready-made app only, not part of this source)
- **You pick what is recorded.** Tick the apps and the microphone. Open an app first if it is not listed, then refresh.
- **Notes with a transcript.** Decisions and action items are marked, and everything is processed on your PC. Its audio is kept for 14 days by default, then only the text.
- **Shortcut.** <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>N</kbd> starts or stops a note. Ask the others before you record them.

**Everyday use**
- **Your shortcut.** Any safe pair of Win, Ctrl, Alt and Shift. Combinations that clash with Windows are refused.
- **Stays out of the way.** Closing the window keeps Echo in the tray. It can start with Windows.

## Shortcuts

| Keys | What happens |
|---|---|
| Hold <kbd>Win</kbd> <kbd>Alt</kbd> | Talk, then release to insert |
| Tap them twice, or press <kbd>Space</kbd> while holding | Hands-free: talk without holding |
| <kbd>Esc</kbd> | Cancel, nothing is inserted |
| <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>Z</kbd> | Insert the last text again |
| <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>X</kbd> | Copy the last text |

## How it works

```mermaid
flowchart LR
  A[Hold the shortcut<br>and talk] --> B[Speech to text<br>on your PC] --> C[Cleanup<br>rules or model] --> D[Meaning check] --> E[Typed at your cursor]
```

1. **Listen.** The microphone is open only while you dictate.
2. **Speech to text.** An open model on your PC turns the audio into words. It starts working at your pauses, so long dictations finish sooner.
3. **Cleanup.** Rules, and a small language model if you have one, remove fillers and add punctuation.
4. **Check.** The cleaned text is compared with what you said. Risky changes are thrown away.
5. **Insert.** The text is pasted into your app and your clipboard is put back.

## Get Echo

**Ready-made app:** [download the installer](https://tryecho.pages.dev/download/Echo-Setup.exe). It is a small file that downloads the rest (about 400 MB) and shows its progress.

- 64-bit Windows 11, a microphone, about 1 GB of free space. English by default.
- It is not code-signed yet. If Windows warns you, choose **More info**, then **Run anyway**.
- It tells you when a new version is out.

## Privacy

- Dictation audio is processed on your PC and is not saved.
- History stays on your PC, for as long as you choose, and you can delete it.
- No account and no telemetry.
- The internet is used to download models and, in the ready-made app, to check for new versions (you can turn that off). If you choose your own online service, your audio or text goes to that service.

## Run from source

You need 64-bit Windows 11 and Python 3.13.

```powershell
git clone https://github.com/Rohith1460/echo-dictation.git
```

```powershell
cd echo-dictation; powershell -ExecutionPolicy Bypass -File install.ps1
```

The script installs the packages, downloads a speech model and puts an Echo shortcut on your Desktop. Without a cleanup model, Echo tidies text with rules. To build `Echo.exe`, run `python scripts/build_exe.py`.

## Train your own cleanup model

Write pairs of what was said and what should be typed, one per line, like [these examples](training/example_pairs.jsonl):

```json
{"raw": "um so we meet at two actually three", "clean": "So we meet at three."}
```

```powershell
pip install torch "transformers>=4.45" sentencepiece
```

```powershell
python training/train.py my_pairs.jsonl
```

This fine-tunes `t5-small` and saves it under `models/`, where Echo picks it up on the next start. A few thousand varied pairs give useful results. The ready-made app comes with its own model, which is not part of this repository.

## Project layout

| Folder | What is in it |
|---|---|
| `echo/` | Microphone, speech to text, keyboard shortcut, floating pill, history, text insertion |
| `phraser/` | Cleanup rules, model runner and meaning check |
| `app/` | Desktop window, tray and interface |
| `server/` | Local server behind the interface, on your PC only |
| `training/` | Trainer for your own cleanup model |

## Contributing and licence

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The code is [MIT licensed](LICENSE). Third-party parts keep their own terms: [THIRD_PARTY.md](THIRD_PARTY.md).
