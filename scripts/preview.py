#!/usr/bin/env python3
"""Render the README to PNG in light and dark, with every animation at its end state.

Why: the SVGs fade in from opacity 0. A screenshot taken at load time, or in a paused
browser pane, shows a blank card. This script injects a static style into each SVG,
lays the README out at GitHub's content width (830 px), renders it with headless
Chrome, and cuts the result into slices short enough to read.

    python3 scripts/preview.py [out_dir]          # default out_dir: ./.preview
    python3 scripts/preview.py out --at 3.5       # also render header.svg with the clock pinned at 3.5 s
"""
import base64
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ("<style>*{animation:none!important}.draw{stroke-dashoffset:0!important}"
          ".pulse{opacity:0!important}</style></svg>")
BG = {"light": "#ffffff", "dark": "#0d1117"}
CHROME = next((c for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
               if shutil.which(c)), None)


def chrome(url, png, w, h, budget=None):
    cmd = [CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
           f"--window-size={w},{h}", f"--screenshot={png}", url]
    if budget is not None:
        cmd.insert(1, f"--virtual-time-budget={budget}")
    subprocess.run(cmd, check=True, capture_output=True)


def data_uri(path):
    if path.suffix == ".gif":  # shown as its first frame
        return "data:image/gif;base64," + base64.b64encode(path.read_bytes()).decode()
    s = path.read_text().replace("</svg>", STATIC)
    return "data:image/svg+xml;base64," + base64.b64encode(s.encode()).decode()


def main():
    if not CHROME:
        sys.exit("needs google-chrome or chromium on PATH")
    args = sys.argv[1:]
    at = None
    if "--at" in args:
        i = args.index("--at")
        at = float(args[i + 1])
        del args[i:i + 2]
    out = Path(args[0] if args else ROOT / ".preview").resolve()
    out.mkdir(parents=True, exist_ok=True)
    readme = (ROOT / "README.md").read_text()
    for theme, bg in BG.items():
        body = re.sub(r"<source[^>]*/>", "", readme)
        body = re.sub(r'src="assets/light/([^"]+)"',
                      lambda m: f'src="{data_uri(ROOT / "assets" / theme / m.group(1))}"', body)
        body = re.sub(r"(?m)^\s*$", "<br>", body)  # blank lines act as paragraph gaps, as on GitHub
        page = out / f"{theme}.html"
        page.write_text(f'<html><body style="margin:0;background:{bg}">'
                        f'<div style="width:830px;margin:24px auto">{body}</div></body></html>')
        full = out / f"{theme}-full.png"
        chrome(page.as_uri(), full, 880, 6000)
        subprocess.run(["convert", str(full), "-trim", "+repage", "-crop", "880x1300", "+repage",
                        str(out / f"{theme}-%02d.png")], check=True)
        full.unlink()
    if at is not None:
        # Inline the SVG, then pin every animation at t. Virtual time is not reliable here.
        svg = (ROOT / "assets/light/header.svg").read_text()
        page = out / "header-at.html"
        page.write_text(f'<html><body style="margin:0">{svg}<script>document.getAnimations()'
                        f'.forEach(a=>{{a.pause();a.currentTime={at * 1000:.0f}}})</script></body></html>')
        chrome(page.as_uri(), out / f"header-t{at:g}.png", 1000, 300, budget=500)
    print("\n".join(sorted(str(p) for p in out.glob("*.png"))))


if __name__ == "__main__":
    main()
