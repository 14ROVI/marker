"""Render the promo video.

  uv run promo/render.py                 the full video -> promo/marker-promo.mp4
  uv run promo/render.py --stills 2 5.5  just those moments -> build/promo/still-*.png
"""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
WORK = HERE.parent / "build" / "promo"
URL = (HERE / "index.html").resolve().as_uri() + "#render"


def open_page(p):
    page = p.chromium.launch().new_page(viewport={"width": 1920, "height": 1080})
    page.on("pageerror", lambda e: print("page error:", e, file=sys.stderr))
    page.goto(URL)
    page.evaluate("ready.then(() => seek(0))")
    page.wait_for_timeout(200)
    return page


def shoot(jobs):
    with sync_playwright() as p:
        page = open_page(p)
        for t, path in jobs:
            page.evaluate("t => seek(t)", t)
            page.screenshot(path=path)
    return len(jobs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", nargs="+", type=float)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("-o", "--output", default=str(HERE / "marker-promo.mp4"))
    args = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)

    if args.stills:
        shoot([(t, WORK / f"still-{t:05.2f}.png") for t in args.stills])
        return

    with sync_playwright() as p:
        cues = open_page(p).evaluate("soundCues()")
    (WORK / "cues.json").write_text(json.dumps(cues))
    subprocess.run([sys.executable, HERE / "music.py", WORK / "cues.json", WORK / "music.wav"], check=True)

    frames = WORK / "frames"
    frames.mkdir(exist_ok=True)
    for old in frames.glob("*.png"):
        old.unlink()
    count = round(cues["duration"] * args.fps)
    jobs = [(i / args.fps, frames / f"{i:05d}.png") for i in range(count)]
    chunk = 60
    done = 0
    with ProcessPoolExecutor(args.workers) as pool:
        for n in pool.map(shoot, [jobs[i : i + chunk] for i in range(0, count, chunk)]):
            done += n
            print(f"\r{done}/{count} frames", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)

    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-framerate", str(args.fps), "-i", frames / "%05d.png", "-i", WORK / "music.wav",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "15", "-profile:v", "high",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
        "-t", str(cues["duration"]), "-movflags", "+faststart", args.output,
    ], check=True)  # fmt: skip
    print(args.output, f"{Path(args.output).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
