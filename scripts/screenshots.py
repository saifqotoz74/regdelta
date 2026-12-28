"""Capture the UI for the README. Usage: python3 scripts/screenshots.py [port]"""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else "8011"
BASE = f"http://127.0.0.1:{PORT}"
OUT = Path("docs/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

PAGES = [
    ("overview", "/#/overview"),
    ("feed", "/#/feed"),
    ("document", "/#/doc/1"),
    ("review", "/#/review"),
    ("proposal", "/#/proposal/2"),
    ("policies", "/#/policies"),
    ("audit", "/#/audit"),
]


def wait_ready():
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/api/overview", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise SystemExit("server did not start")


def main():
    wait_ready()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 980}, device_scale_factor=1)
        for name, path in PAGES:
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=False)
            print("shot", name)
        browser.close()


if __name__ == "__main__":
    main()
