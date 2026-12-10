#!/usr/bin/env python3
"""Render assets/<theme>/map.svg into an endless, smooth assets/<theme>/map.gif.

The map's CSS animation is one seamless period (data-period on the <svg>). This
script pins the animation clock at each frame time, screenshots it with headless
Chrome, and joins the frames with ffmpeg (palette pass, no dithering).
Needs google-chrome (or chromium) and ffmpeg. build.py runs it for you.
"""
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FPS = 25        # smooth, and small enough to keep the file light
SCALE = 2       # render at 2x, then scale down: sharper text
OUT_W = 1200    # GIF width in pixels
PER_SHOT = 15   # frames per Chrome screenshot
COLS = 3        # grid columns on that screenshot
CHROME = next((c for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
               if shutil.which(c)), None)


def render(theme):
    src = ROOT / "assets" / theme / "map.svg"
    svg = src.read_text()
    period = float(re.search(r'data-period="([\d.]+)"', svg).group(1))
    w, h = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', svg).groups())
    n = round(period * FPS)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        batches = [list(range(i, min(i + PER_SHOT, n))) for i in range(0, n, PER_SHOT)]

        def shot(b, frames):
            # One page holds a grid of copies. Each copy is pinned at its own frame time,
            # so one Chrome start renders PER_SHOT frames.
            cells = "".join(f'<div style="width:{w}px;height:{h}px;overflow:hidden">{svg}</div>' for _ in frames)
            times = [i / FPS * 1000 for i in frames]
            page = tmp / f"b{b}.html"
            page.write_text(f'<html><body style="margin:0;display:grid;grid-template-columns:repeat({COLS},{w}px)">'
                            f"{cells}<script>const T={times};document.querySelectorAll('body>div>svg').forEach((s,k)=>"
                            "s.getAnimations({subtree:true}).forEach(a=>{a.pause();a.currentTime=T[k]}))</script></body></html>")
            rows = -(-PER_SHOT // COLS)
            sheet = tmp / f"b{b}.png"
            subprocess.run([CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}/prof{b}",
                            "--virtual-time-budget=1000", "--disable-dev-shm-usage", f"--force-device-scale-factor={SCALE}",
                            f"--window-size={COLS * w},{rows * h}", f"--screenshot={sheet}", page.as_uri()],
                            check=True, capture_output=True)
            subprocess.run(["magick", str(sheet), "-crop", f"{w * SCALE}x{h * SCALE}", "+repage",
                            str(tmp / f"b{b}-%02d.png")], check=True)
            for k, i in enumerate(frames):  # tiles come out in row-major order, like the grid
                (tmp / f"b{b}-{k:02d}.png").rename(tmp / f"f{i:04d}.png")

        with ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda a: shot(*a), enumerate(batches)))
        out = src.with_suffix(".gif")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{tmp}/f%04d.png",
                        "-vf", f"scale={OUT_W}:-1:flags=lanczos,split[a][b];"
                               "[a]palettegen=max_colors=40:stats_mode=diff[p];"
                               "[b][p]paletteuse=dither=none:diff_mode=rectangle",
                        "-loop", "0", str(out)], check=True)
    print(f"{out.relative_to(ROOT)}: {n} frames, {period:g} s loop, {out.stat().st_size // 1024} KB")


def main():
    if not CHROME or not shutil.which("ffmpeg"):
        print("gif.py: needs google-chrome (or chromium) and ffmpeg. Skipped: map.gif is not updated.")
        return
    for theme in ("light", "dark"):
        render(theme)


if __name__ == "__main__":
    main()
