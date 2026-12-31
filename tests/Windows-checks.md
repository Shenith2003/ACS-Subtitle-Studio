# ACS Subtitle Studio on Windows 11

Tested on Windows 11 Pro x64 with Python 3.12.10, FFmpeg and ffprobe 9.1. Tests used Whisper Small, Auto detect, and Compact translation.

## First-launch model setup

The Windows desktop editor automatically started a fixture download in an isolated cache. UI Automation observed live model and overall percentages, paused the transfer, expanded Details, resumed and confirmed six ready models at 100%. A separate network test used an empty temporary cache for all 15 non-weight files across the six pinned repositories. All digests matched. Another test resumed a real translation file at byte 1,900,000 and verified the result against the local copy.

The regression tests use small in-memory responses for the transfer, interruption, restart, checksum, low disk space and shared cache cases. They do not require network access.

## Standalone EXE

Copied only the EXE into a temporary directory outside the checkout. The working directory was empty and PATH contained only the Windows and System32 directories. The existing per-user model cache was available.

- The packaged editor and a 29.35-second local video opened. Four byte-range requests succeeded on each of the original video and the forced FFmpeg preview.
- Compact generation wrote six UTF-8 Sinhala cues with one marked for review. Speech timing corrected a delayed SRT by −1.520 seconds. Batch Sync matched two episodes and wrote two synced SRTs.
- Exit closed the listener and all processes in the test job. The desktop window loaded a clip by argument, then opened a second clip through the native Windows file picker. Play, pause and a five-second seek advanced the displayed position to 00:00:06.067.

This check used the installed WebView2 Runtime. It did not simulate a first-time download on another PC.

## Desktop window

The desktop shortcut and `Start-ACS-Studio.cmd` both opened a maximized ACS window using WebView2. The launcher returned immediately after starting the window, including when passed a video path containing spaces. The server-only `--no-browser` option still supported session and exit requests.

The desktop player played a 29.35-second clip, sought to 8.5 seconds, entered fullscreen and restored the editor. The compatible preview reached nine seek positions in both directions. Open video, Open SRT and Save SRT used Windows dialogs. The saved file contained UTF-8 Sinhala text. Download SRT opened a Save As dialog, which was cancelled in this check.

Compact generation detected Spanish and produced six Sinhala cues with one marked for review. Cancelling an exit request let generation continue. Speech timing only applied a −1.520 s adjustment to the delayed SRT. Batch Sync matched two test episodes and wrote two synced SRTs. Closing the window with either Exit or × stopped the local server.

The Chrome checks below were recorded before the desktop launch change.

## Playback and disconnects

Chrome decoded H.264 video and AAC audio from the 49.7-second clip and the FFmpeg compatible preview. Each player reached all nine requested positions, including backward jumps, then resumed playback with advancing video frames and decoded audio.

For each stream, 20 local TCP clients closed abruptly after the first part of a range response. The next suffix request returned HTTP 206 with 512 bytes, the session stayed responsive, and the server error log remained empty. A separate test injected a Windows connection abort during a video write and checked that only one response was started. The browser did not independently produce a visible WinError 10053.

## Generate Sinhala

Two Windows speech synthesis voices spoke ten English lines. The local file `train.reference.json` records their text and timings. The generated transcript matched the spoken words ignoring punctuation and case. The raw UTF-8 file `train.srt` had 17 non-overlapping cues. Each utterance's first cue started within 170 ms of the reference. A spurious closing sentence from the initial run disappeared after filtering improbable segments with collapsed word times.

The original Compact run lost the kitchen table, mistranslated umbrella, and referred to the train tickets as people. A repeat with the new spoken Sinhala translation produced all 17 cues without manual edits. It kept the table and the phone, referred back to the tickets in the next reply, and used “කුඩේ” for umbrella.

An additional local 29.35-second clip had six alternating English and Spanish utterances on one audio track. Multi-Language Auto Detect with Small and Compact recognized all six in order. The slower recognition retry recovered “dos billetes” on the Spanish request. The generated SRT preserved two tickets, Madrid, the sister, the family visit to Spain, and the closing thanks and travel wish. Cue starts differed from the reference by at most 85 ms and ends by at most 123 ms. One wording check appeared in the editor. Both exports matched the generated UTF-8 cue text and timing. Review marks are a heuristic and may miss errors.

## Auto Sync and editing

The input Sinhala SRT `train.delayed.srt` was delayed by 1,500 ms. All methods preserved the ten original Sinhala lines.

| Method | Windows result |
| --- | --- |
| Dialogue anchors | Matched all ten anchors. Shifted by −1,566 ms with no drift. All times were 66 ms early. Repeating the check produced the same SRT. |
| Speech timing only | Shifted by −1,520 ms. All times were 20 ms early. |
| Match every cue | Matched all ten cues individually. Largest absolute start and end differences were 170 ms and 115 ms. |

While playing, changing just one cue by 100 ms kept the typed draft. Applying the text updated the overlay. The downloaded UTF-8 file contained the edited text and timing, and Undo restored both. The native Windows Save dialog was outside this check.

## Repeat the checks

Video, subtitle files and generated test results stay on the local machine. On a fresh checkout, run the [clip generator](media/make_clip.py) from the project root with FFmpeg and the Microsoft David and Zira Desktop voices installed.

```powershell
rtk proxy py -3.12 tests\media\make_clip.py
```

Launch `Start-ACS-Studio.cmd`, open `tests\media\train.mp4`, and run Generate Sinhala SRT. Open `train.delayed.srt` fresh before each sync method. Compare the result with `train.reference.json`. The fixture has clean synthetic English speech. Accuracy with overlapping voices, music, other languages and long films remains unmeasured.

The automated regression tests need the app dependencies but no model downloads. They also cover empty subtitle blocks, malformed timestamps and Sinhala SRT round trips. From the workspace root run

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```
