import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def demo_url(tmp_path_factory):
    directory = tmp_path_factory.mktemp("irms-browser")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + (directory / "demo.sqlite").as_posix(),
           "IRMS_DEMO_PORT": str(port), "NO_SHOW_ENABLED": "false"}
    process = subprocess.Popen([sys.executable, str(ROOT / "scripts/dev/demo_server.py")], cwd=ROOT, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Demo server exited")
            try:
                urllib.request.urlopen(url + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        else:
            raise RuntimeError("Demo server did not start")
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def page(demo_url):
    with sync_playwright() as playwright:
        executable = os.environ.get("IRMS_BROWSER_EXECUTABLE")
        if not executable and sys.platform == "win32":
            chrome = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe"
            if not Path(playwright.chromium.executable_path).exists() and chrome.exists():
                executable = str(chrome)
        options = {"executable_path": executable} if executable else {}
        browser = playwright.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(demo_url + "/login")
        page.get_by_label("Email").fill("admin@irms.edu")
        page.get_by_label("Password").fill("Password123!")
        page.get_by_role("button", name="Sign in").click()
        page.wait_for_url("**/dashboard")
        yield page
        browser.close()
