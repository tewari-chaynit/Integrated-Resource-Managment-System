"""Capture full-page application screens and a narrated live browser walkthrough."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SCREEN = ROOT / "docs/screenshots"
VIDEO = ROOT / "output/video"
SCENES = [
    ("dashboard", "/dashboard", "The dashboard summarizes campus resources, open maintenance reports, and pending requests. Administrators can review requests here."),
    ("resources", "/resources", "The resource inventory lists campus rooms and equipment. Open a resource to inspect its details and request a time slot."),
    ("bookings", "/bookings?view=calendar", "The booking calendar displays reservations by campus date. Select a day to inspect the associated bookings."),
    ("waitlist", "/advanced?tab=waitlist", "The waitlist records requests for occupied slots. When a slot becomes available, eligible requests can be promoted in priority and age order."),
    ("map", "/advanced?tab=map", "The campus map connects location pins with resources. Administrators can update the image and pin positions."),
    ("forecast", "/advanced?tab=forecast", "The forecast estimates future demand from historical bookings. Its holdout comparison reports mean absolute error against a moving average."),
    ("reports", "/reports", "Reports summarize booking outcomes, resource utilization, and late returns. The date filters and export controls support operational review."),
    ("os-lab", "/os-lab", "The operating systems lab illustrates scheduling and resource safety. A Gantt chart makes the simulated execution order visible."),
]


def sign_in(page, base, email):
    page.goto(base + "/login", wait_until="networkidle")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/dashboard")


def visit(page, base, name, path):
    page.goto(base + path, wait_until="networkidle")
    if name == "os-lab":
        page.get_by_role("button", name="Simulate").click()
        page.get_by_role("heading", name="Gantt chart").wait_for()
    if name == "waitlist":
        page.locator("#waitlist-result").get_by_text("Computer Lab", exact=False).count()


def speak(directory, index, narration):
    script = directory / "speak.ps1"
    script.write_text(
        'param([string]$TextFile, [string]$OutputFile)\n'
        'Add-Type -AssemblyName System.Speech\n'
        '$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer\n'
        '$voice.Rate = 0\n'
        '$voice.SetOutputToWaveFile($OutputFile)\n'
        '$voice.Speak([System.IO.File]::ReadAllText($TextFile))\n'
        '$voice.Dispose()\n', encoding="utf-8")
    text = directory / f"narration-{index}.txt"
    text.write_text(narration, encoding="utf-8")
    output = directory / f"narration-{index}.wav"
    subprocess.run(["powershell", "-NoProfile", "-File", str(script),
                    str(text), str(output)], check=True, capture_output=True)
    with wave.open(str(output)) as audio:
        seconds = audio.getnframes() / audio.getframerate()
    return output, seconds


def main():
    SCREEN.mkdir(parents=True, exist_ok=True)
    VIDEO.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="irms-evidence-") as temp:
        directory = Path(temp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {**os.environ, "DATABASE_URL": "sqlite:///" + (directory / "evidence.sqlite").as_posix(),
               "IRMS_DEMO_PORT": str(port), "NO_SHOW_ENABLED": "false"}
        server = subprocess.Popen([sys.executable, str(ROOT / "scripts/dev/demo_server.py")],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(150):
                try:
                    urllib.request.urlopen(base + "/health", timeout=1).close()
                    break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("Evidence server exited before startup")
                    time.sleep(.2)
            else:
                raise RuntimeError("Evidence server did not start")
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(base + "/login", wait_until="networkidle")
                page.screenshot(path=str(SCREEN / "login.png"), full_page=True)
                sign_in(page, base, "admin@irms.edu")
                for name, path, _ in SCENES:
                    visit(page, base, name, path)
                    page.evaluate("window.scrollTo(0, 0)")
                    page.screenshot(path=str(SCREEN / f"{name}.png"), full_page=True)
                page.goto(base + "/dashboard", wait_until="networkidle")
                page.locator(".user-menu summary").click()
                page.get_by_role("button", name="Dark mode").click()
                page.locator(".user-menu summary").click()
                page.screenshot(path=str(SCREEN / "dark-dashboard.png"), full_page=True)
                student = browser.new_page(viewport={"width": 1440, "height": 900})
                sign_in(student, base, "student@irms.edu")
                student.screenshot(path=str(SCREEN / "student-dashboard.png"), full_page=True)
                mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                sign_in(mobile, base, "student@irms.edu")
                mobile.get_by_role("button", name="Expand navigation").click()
                mobile.screenshot(path=str(SCREEN / "mobile-navigation.png"), full_page=True)
                page.context.close()
                student.context.close()
                mobile.context.close()
                if "--screenshots-only" in sys.argv:
                    browser.close()
                    return
                try:
                    audio = [speak(directory, i, line) for i, (_, _, line) in enumerate(SCENES)]
                except (OSError, subprocess.CalledProcessError, wave.Error):
                    audio = None
                context = browser.new_context(viewport={"width": 1280, "height": 800},
                    record_video_dir=str(directory / "recording"), record_video_size={"width": 1280, "height": 800})
                started = time.monotonic()
                recording = context.new_page()
                sign_in(recording, base, "admin@irms.edu")
                offsets = []
                for index, (name, path, _) in enumerate(SCENES):
                    visit(recording, base, name, path)
                    offsets.append(time.monotonic() - started)
                    seconds = audio[index][1] if audio else 12
                    recording.wait_for_timeout(int((seconds + 1.5) * 1000))
                context.close()
                browser.close()
            clip = next((directory / "recording").glob("*.webm"))
            # Match spoken segments to the live navigation, allowing time for page loads.
            subtitles = directory / "walkthrough.srt"
            def stamp(seconds):
                millis = round(seconds * 1000)
                return f"{millis//3600000:02d}:{millis//60000%60:02d}:{millis//1000%60:02d},{millis%1000:03d}"
            subtitles.write_text("\n\n".join(
                f"{i+1}\n{stamp(offset)} --> {stamp(offset + (audio[i][1] if audio else 12))}\n{SCENES[i][2]}"
                for i, offset in enumerate(offsets)), encoding="utf-8")
            if audio is None:
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(clip), "-i", str(subtitles),
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                                "-c:s", "mov_text", "-movflags", "+faststart",
                                str(VIDEO / "IRMS_Live_Walkthrough.mp4")],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                (VIDEO / "Narration.txt").write_text("\n\n".join(line for _, _, line in SCENES), encoding="utf-8")
                return
            joined = directory / "voice.wav"
            with wave.open(str(audio[0][0])) as first:
                params = first.getparams()
            with wave.open(str(joined), "wb") as target:
                target.setparams(params)
                cursor = 0
                for (filename, _), offset in zip(audio, offsets):
                    with wave.open(str(filename)) as source:
                        target.writeframes(b"\0" * max(0, int((offset - cursor) * source.getframerate()) *
                                                       source.getnchannels() * source.getsampwidth()))
                        target.writeframes(source.readframes(source.getnframes()))
                        cursor = offset + source.getnframes() / source.getframerate()
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(clip), "-i", str(joined),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
                            "-i", str(subtitles), "-c:s", "mov_text", "-c:a", "aac", "-af", "apad", "-shortest", "-movflags", "+faststart",
                            str(VIDEO / "IRMS_Live_Narrated_Walkthrough.mp4")],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            (VIDEO / "Narration.txt").write_text("\n\n".join(line for _, _, line in SCENES), encoding="utf-8")
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
