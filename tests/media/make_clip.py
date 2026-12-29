"""Build a local Windows test clip plus delayed Sinhala subtitles. No network needed."""

import json
from pathlib import Path
import subprocess
import tempfile
import wave


HERE = Path(__file__).resolve().parent
DELAY_MS = 1500
# Gap before the line (ms), English dialogue, Sinhala reference
LINES = [
    (1700, "Good morning. Did you sleep well?", "සුබ උදෑසනක්! හොඳට නිදාගත්තද?"),
    (1250, "Yes, thank you. What time is it now?", "ඔව්, ස්තූතියි. දැන් වෙලාව කීයද?"),
    (2050, "It's almost seven. We need to leave soon.", "හතට කිට්ටුයි. අපි ඉක්මනට යන්න ඕනේ."),
    (950, "Where did you put the train tickets?", "ඔයා කෝච්චි ටිකට් ටික කොහෙද තිබ්බේ?"),
    (2500, "They're on the kitchen table, next to your phone.", "ඔයාගේ ෆෝන් එක ළඟ, කුස්සියේ මේසෙ උඩ තියෙනවා."),
    (1250, "I found them. Do we have time for breakfast?", "ඒවා හම්බ වුණා. අපිට උදේට කන්න වෙලාව තියෙනවද?"),
    (1850, "We can buy some bread at the station.", "අපිට ස්ටේෂන් එකෙන් පාන් ටිකක් ගන්න පුළුවන්."),
    (1000, "Wait a minute. I forgot my umbrella.", "පොඩ්ඩක් ඉන්න. මට කුඩේ අමතක වුණා."),
    (2900, "Don't worry. I already packed it in your bag.", "බය වෙන්න එපා. මම ඒක ඔයාගේ බෑග් එකට දැම්මා."),
    (1400, "Thank you. Let's go before it starts raining.", "ස්තූතියි. වහින්න කලින් අපි යමු."),
]


def stamp(ms):
    seconds, millis = divmod(ms, 1000)
    mins, sec = divmod(seconds, 60)
    return f"{mins // 60:02}:{mins % 60:02}:{sec:02},{millis:03}"


def has_speech(window):
    samples = memoryview(window).cast("h")
    return sum(v * v for v in samples) >= len(samples) * 71 ** 2


def build(folder):
    # Use Windows PowerShell's built-in System.Speech voices.
    (folder / "lines.json").write_text(json.dumps([s for _, s, _ in LINES]), encoding="ascii")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", """
        $ErrorActionPreference = 'Stop'
        Add-Type -AssemblyName System.Speech
        $speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $voices = @('Microsoft David Desktop', 'Microsoft Zira Desktop')
        $speaker.Rate = -1
        $lines = Get-Content -Raw lines.json | ConvertFrom-Json
        for ($i = 0; $i -lt $lines.Length; $i++) {
            $speaker.SelectVoice($voices[$i % 2])
            $speaker.SetOutputToWaveFile((Join-Path (Get-Location) "$i.wav"))
            $speaker.Speak($lines[$i])
            $speaker.SetOutputToNull()
        }
        $speaker.Dispose()
    """], check=True, cwd=folder)

    srt, ref = [], []
    with wave.open(str(folder / "dialogue.wav"), "wb") as track:
        for i, (gap, english, sinhala) in enumerate(LINES):
            with wave.open(str(folder / f"{i}.wav"), "rb") as source:
                assert (source.getnchannels(), source.getsampwidth()) == (1, 2)
                rate = source.getframerate()
                if i == 0:
                    track.setparams((1, 2, rate, 0, "NONE", ""))
                assert track.getframerate() == rate
                pcm = source.readframes(source.getnframes())
            # Measure the active span on 10 ms windows, excluding the SAPI tail.
            size = 2 * round(rate / 100)
            active = [j for j in range(0, len(pcm), size)
                      if has_speech(pcm[j:j + size])]
            track.writeframes(b"\x00\x00" * round(gap * rate / 1000))
            start = round(track.tell() * 1000 / rate)
            track.writeframes(pcm[active[0]:active[-1] + size])
            end = round(track.tell() * 1000 / rate)
            ref.append(dict(start_ms=start, end_ms=end, english=english, sinhala=sinhala))
            srt.append(f"{i + 1}\n{stamp(start + DELAY_MS)} --> {stamp(end + DELAY_MS)}\n{sinhala}\n")
        track.writeframes(b"\x00\x00" * round(2.8 * rate))
        duration = track.tell() / rate

    (HERE / "train.reference.json").write_text(
        json.dumps(dict(delay_ms=DELAY_MS, cues=ref), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (HERE / "train.delayed.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"Clip duration {duration:.3f} s", flush=True)
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-nostdin", "-n", "-f", "lavfi", "-i",
        f"testsrc2=size=960x540:rate=24:duration={duration}",
        "-i", str(folder / "dialogue.wav"), "-vf",
        r"drawbox=x=0:y=0:w=iw:h=72:color=0x0b1522:t=fill,"
        r"drawtext=fontfile='C\:/Windows/Fonts/consola.ttf':text='ACS   /   LOCAL PLAYBACK TEST':fontcolor=white:fontsize=24:x=26:y=25,"
        r"drawtext=fontfile='C\:/Windows/Fonts/consola.ttf':text='%{pts\:hms}':fontcolor=0x61ecbf:fontsize=32:x=w-tw-26:y=20",
        "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-b:v", "1450k",
        "-g", "24", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-b:a", "96k",
        "-movflags", "+faststart", str(HERE / "train.mp4"),
    ], cwd=folder, check=True)


if __name__ == "__main__":
    for name in ("train.mp4", "train.reference.json", "train.delayed.srt"):
        if (HERE / name).exists():
            raise SystemExit(f"Already exists: {name}. Run in a fresh directory to rebuild.")
    with tempfile.TemporaryDirectory(dir=HERE) as work:
        build(Path(work))
