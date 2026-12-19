"""Capture real IRMS screens and build a captioned 128-second walkthrough."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[2]
SCREEN = ROOT / "docs/screenshots"
VIDEO = ROOT / "output/video"
SCENES = [
    ("dashboard", "/dashboard", "Campus dashboard", "Review live occupancy and pending requests."),
    ("resources", "/resources", "Resource inventory", "Filter rooms and equipment, then open a resource to book it."),
    ("bookings", "/bookings?view=calendar", "Booking calendar", "Select a date to inspect approved and pending reservations."),
    ("waitlist", "/advanced?tab=waitlist", "Waitlist", "Join a desired slot and follow its promotion or withdrawal."),
    ("map", "/advanced?tab=map", "Campus map", "Select a location pin to see its linked resources."),
    ("forecast", "/advanced?tab=forecast", "Demand forecast", "Compare operating-hours utilization and holdout error."),
    ("reports", "/reports", "Operational reports", "Filter by date and export resource results as PDF or CSV."),
    ("os-lab", "/os-lab", "OS resource lab", "Simulate scheduling and inspect the Gantt chart."),
]


def main():
    SCREEN.mkdir(parents=True, exist_ok=True)
    VIDEO.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="irms-walkthrough-") as directory:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {**os.environ, "DATABASE_URL": "sqlite:///" + (Path(directory) / "demo.sqlite").as_posix(),
               "IRMS_DEMO_PORT": str(port), "NO_SHOW_ENABLED": "false"}
        server = subprocess.Popen([sys.executable, str(ROOT / "scripts/dev/demo_server.py")], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError("Local server did not start")
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                page.goto(base + "/login")
                page.get_by_label("Email").fill("admin@irms.edu")
                page.get_by_label("Password").fill("Password123!")
                page.get_by_role("button", name="Sign in").click()
                page.wait_for_url("**/dashboard")
                for name, path, _, _ in SCENES:
                    page.goto(base + path, wait_until="domcontentloaded")
                    if name == "os-lab":
                        page.get_by_role("button", name="Simulate").click()
                        page.get_by_role("heading", name="Gantt chart").scroll_into_view_if_needed()
                    if name == "forecast":
                        page.get_by_role("heading", name="Demand forecast and maintenance").wait_for()
                    page.screenshot(path=str(SCREEN / f"{name}.png"))
                browser.close()
            font_path = Path("C:/Windows/Fonts/segoeui.ttf")
            font = ImageFont.truetype(str(font_path), 28) if font_path.exists() else ImageFont.load_default(size=28)
            small = ImageFont.truetype(str(font_path), 20) if font_path.exists() else ImageFont.load_default(size=20)
            listing = []
            for i, (name, _, title, caption) in enumerate(SCENES):
                shot = Image.open(SCREEN / f"{name}.png").convert("RGB").resize((1280, 800))
                frame = Image.new("RGB", (1280, 920), "#0F172A")
                frame.paste(shot, (0, 0))
                draw = ImageDraw.Draw(frame)
                draw.rectangle((0,800,1280,805), fill="#4F46E5")
                draw.text((32,814), f"{i+1:02d}  {title}", font=font, fill="white")
                draw.text((32,858), caption, font=small, fill="#CBD5E1")
                frame_path = Path(directory) / f"frame-{i}.png"
                frame.save(frame_path)
                listing.extend([f"file '{frame_path.as_posix()}'", "duration 16"])
            listing.append(f"file '{(Path(directory) / 'frame-7.png').as_posix()}'")
            manifest = Path(directory) / "frames.txt"
            manifest.write_text("\n".join(listing), encoding="utf8")
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "concat", "-safe", "0", "-i", str(manifest),
                            "-vf", "fps=4,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                            "-movflags", "+faststart", str(VIDEO / "IRMS_Walkthrough.mp4")], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
