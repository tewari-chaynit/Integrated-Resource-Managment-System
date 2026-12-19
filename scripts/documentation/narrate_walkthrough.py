"""Add offline Piper narration to the live browser recording.

Run with --model PATH to an English Piper ONNX model and its adjacent JSON.
Install piper-tts in the active environment or pass --deps for a target directory.
"""
import argparse
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[2]


def seconds(stamp):
    hours, minutes, rest = stamp.split(":")
    return int(hours)*3600 + int(minutes)*60 + float(rest.replace(",", "."))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--deps", type=Path)
    args = parser.parse_args()
    if args.deps:
        sys.path.insert(0, str(args.deps.resolve()))
    from piper_tts import PiperVoice

    video = ROOT / "output/video/IRMS_Live_Walkthrough.mp4"
    output = ROOT / "output/video/IRMS_Live_Narrated_Walkthrough.mp4"
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    voice = PiperVoice.load(args.model)
    with tempfile.TemporaryDirectory(prefix="irms-voice-") as temp:
        temp = Path(temp)
        subtitles = temp / "captions.srt"
        subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(video),
                        "-map", "0:s:0", str(subtitles)], check=True)
        cues = []
        for block in re.split(r"\n\s*\n", subtitles.read_text(encoding="utf-8-sig").strip()):
            lines = block.splitlines()
            if len(lines) < 3 or " --> " not in lines[1]:
                continue
            start, end = lines[1].split(" --> ")
            cues.append((seconds(start), seconds(end), " ".join(lines[2:])))
        if not cues:
            raise ValueError("No narration cues found in recording")
        segments = []
        for i, (start, end, text) in enumerate(cues):
            wav = temp / f"voice-{i}.wav"
            with wave.open(str(wav), "wb") as target:
                voice.synthesize_wav(text, target)
            with wave.open(str(wav), "rb") as source:
                duration = source.getnframes() / source.getframerate()
            available = (cues[i+1][0] if i+1 < len(cues) else end + 1) - start - .3
            if duration > available:
                factor = duration / available
                filters = []
                while factor > 2:
                    filters.append("atempo=2")
                    factor /= 2
                filters.append(f"atempo={factor:.5f}")
                adjusted = temp / f"adjusted-{i}.wav"
                subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(wav),
                                "-af", ",".join(filters), str(adjusted)], check=True)
                wav = adjusted
            segments.append((start, wav))
        narration = temp / "narration.wav"
        cursor = 0
        with wave.open(str(segments[0][1]), "rb") as first:
            params = first.getparams()
        frame_size = params.nchannels * params.sampwidth
        with wave.open(str(narration), "wb") as target:
            target.setparams(params)
            for start, wav in segments:
                frame = round(start * params.framerate)
                target.writeframes(b"\0" * max(0, frame-cursor) * frame_size)
                with wave.open(str(wav), "rb") as source:
                    if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (
                            params.framerate, params.nchannels, params.sampwidth):
                        raise ValueError("Inconsistent voice format")
                    target.writeframes(source.readframes(source.getnframes()))
                    cursor = frame + source.getnframes()
        subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(video), "-i", str(narration),
                        "-map", "0:v:0", "-map", "1:a:0", "-map", "0:s:0", "-c:v", "copy",
                        "-c:a", "aac", "-c:s", "mov_text", "-af", "apad", "-shortest", "-movflags", "+faststart",
                        str(output)], check=True)
    print(output)


if __name__ == "__main__":
    main()
