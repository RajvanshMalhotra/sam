#!/usr/bin/env python3
"""Put Sam's voice under the emulator's silent screen recordings.

    python3 scripts/demo-voice.py <folder with name.mp4, name.start> <folder with the voice tap's .wav files> <out folder>

Each recording's name.start holds the wall-clock ms its recorder started; each .wav from SAM_VOICE_TAP is named by the
ms that line started. A line is laid in at (its ms - the recording's ms), or once the one before it has finished,
as the phone plays them (one reply comes as several lines a moment apart), and the video is copied as it is.
"""
import subprocess
import sys
import wave
from pathlib import Path

FFMPEG = "/Applications/Cardboard.app/Contents/Resources/bin/ffmpeg"
FFPROBE = "/Applications/Cardboard.app/Contents/Resources/bin/ffprobe"
RECORDER_START_MS = 400      # screenrecord's first frame comes a little after it is launched


def duration(path: Path) -> float:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def main(clips: Path, voices: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    lines = sorted((int(w.name.split("-")[0]), w) for w in voices.glob("*.wav"))
    for video in sorted(clips.glob("*.mp4")):
        start_file = video.with_suffix(".start")
        if not start_file.exists():
            continue
        start = int(start_file.read_text().strip()) + RECORDER_START_MS
        length = duration(video)
        said = [(ms - start, w) for ms, w in lines if start - 500 <= ms <= start + length * 1000]
        target = out / video.name
        if not said:
            subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(video), "-c", "copy", str(target)], check=True)
            print(f"{video.name}: no lines")
            continue
        args = [FFMPEG, "-v", "error", "-y", "-i", str(video)]
        parts, free_at = [], 0
        for i, (offset, w) in enumerate(said, start=1):
            args += ["-i", str(w)]
            delay = max(0, offset, free_at)
            with wave.open(str(w)) as clip:
                free_at = delay + int(clip.getnframes() * 1000 / clip.getframerate())
            parts.append(f"[{i}:a]aresample=48000,adelay={delay}|{delay}[a{i}]")
        mix = "".join(f"[a{i}]" for i in range(1, len(said) + 1))
        # Sam still talking when the recording stopped: the last frame holds until he's done, plus a beat
        end = max(length, free_at / 1000 + 0.8)
        graph = (";".join(parts) + f";{mix}amix=inputs={len(said)}:normalize=0,apad[aout]"
                 + f";[0:v]tpad=stop_mode=clone:stop_duration={end - length:.3f}[vout]")
        args += ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-crf", "18",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{end:.3f}", str(target)]
        subprocess.run(args, check=True)
        print(f"{video.name}: {len(said)} lines")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
