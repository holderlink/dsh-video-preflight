#!/usr/bin/env python3
"""Local video preflight for Bilibili uploads.

Checks a file with ffprobe/ffmpeg and an optional cover with Pillow. No network,
no Bilibili API, no upload. Exits 0 even when checks fail; the caller reads the
report and decides.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def find_tool(name: str) -> str | None:
    env = os.environ.get(name.upper())
    if env and Path(env).exists():
        return env
    candidates = [
        rf"D:\Tools\ffmpeg\bin\{name}.exe",
        rf"C:\ffmpeg\bin\{name}.exe",
        rf"C:\Program Files\ffmpeg\bin\{name}.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return shutil.which(name)


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe(path: str) -> dict:
    exe = find_tool("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe not found; set FFPROBE or add ffmpeg/bin to PATH")
    p = run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "ffprobe failed")
    return json.loads(p.stdout)


def loudness(path: str) -> tuple[float | None, float | None]:
    exe = find_tool("ffmpeg")
    if not exe:
        return None, None
    p = run([exe, "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"])
    text = p.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", text)
    peak = re.search(r"max_volume:\s*(-?[\d.]+)\s*dB", text)
    return (float(mean.group(1)) if mean else None, float(peak.group(1)) if peak else None)


def cover_info(path: str) -> dict | None:
    try:
        from PIL import Image
    except Exception:
        return {"error": "Pillow not installed; run pip install pillow"}
    try:
        im = Image.open(path)
        return {
            "width": im.width,
            "height": im.height,
            "format": im.format,
            "bytes": os.path.getsize(path),
            "ratio": round(im.width / im.height, 3) if im.height else 0,
        }
    except Exception as e:
        return {"error": str(e)}


def add(checks: list, level: str, name: str, detail: str):
    checks.append({"level": level, "name": name, "detail": detail})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--cover")
    ap.add_argument("--title", default="")
    ap.add_argument("--desc", default="")
    ap.add_argument("--tags-json", default="[]")
    ap.add_argument("--ai-declare", choices=["true", "false"], default="true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    checks: list[dict] = []
    report: dict = {"file": os.path.abspath(args.file), "checks": checks}
    path = args.file
    if not os.path.isfile(path):
        print(f"FAIL file not found: {path}")
        return 0
    size = os.path.getsize(path)
    report["size"] = size
    add(checks, "pass" if size < 8 * 1024**3 else "fail", "file size",
        f"{size/1024/1024:.1f} MiB" + ("" if size < 8 * 1024**3 else " (over 8 GiB)"))

    try:
        info = probe(path)
    except Exception as e:
        add(checks, "fail", "ffprobe", str(e))
        info = {}
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(fmt.get("duration") or 0)
    report["duration"] = round(duration, 2)
    report["bitrate"] = int(fmt.get("bit_rate") or 0)
    add(checks, "pass" if duration >= 5 else "warn", "duration", f"{duration:.1f}s")
    if video:
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        fps = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
        try:
            num, den = fps.split("/"); fps_v = float(num) / float(den or 1)
        except Exception:
            fps_v = 0
        report["video"] = {"width": w, "height": h, "fps": round(fps_v, 2),
                           "codec": video.get("codec_name"), "pix_fmt": video.get("pix_fmt")}
        add(checks, "pass" if h >= 720 else "fail", "resolution",
            f"{w}x{h}" + ("" if h >= 720 else " (below 720p)"))
        add(checks, "pass" if 0 < fps_v <= 60 else "warn", "fps", f"{fps_v:.2f}")
    else:
        add(checks, "fail", "video stream", "no video stream")
    if audio:
        report["audio"] = {"codec": audio.get("codec_name"), "sample_rate": audio.get("sample_rate"),
                           "channels": audio.get("channels")}
        add(checks, "pass", "audio stream", f"{audio.get('codec_name')} {audio.get('sample_rate')} Hz {audio.get('channels')} ch")
    else:
        add(checks, "warn", "audio stream", "no audio stream")

    mean, peak = loudness(path)
    report["loudness"] = {"mean_db": mean, "peak_db": peak}
    if mean is None:
        add(checks, "warn", "loudness", "could not measure")
    else:
        add(checks, "pass" if -20 <= mean <= -12 else "warn", "loudness mean",
            f"{mean:.1f} dB" + ("" if -20 <= mean <= -12 else " (target -16..-14)"))
        if peak is not None:
            add(checks, "fail" if peak > -1.0 else "pass", "loudness peak",
                f"{peak:.1f} dB" + (" (clipping risk)" if peak > -1.0 else ""))

    title = args.title.strip()
    desc = args.desc.strip()
    try:
        tags = json.loads(args.tags_json)
        if not isinstance(tags, list):
            tags = []
    except Exception:
        tags = []
    if title:
        add(checks, "pass" if len(title) <= 80 else "fail", "title length",
            f"{len(title)}/80" + ("" if len(title) <= 80 else " (over limit)"))
    if desc:
        add(checks, "pass" if len(desc) <= 2000 else "fail", "description length",
            f"{len(desc)}/2000" + ("" if len(desc) <= 2000 else " (over limit)"))
    if tags:
        add(checks, "pass" if 1 <= len(tags) <= 10 else "fail", "tags",
            f"{len(tags)}/10" + ("" if 1 <= len(tags) <= 10 else " (must be 1-10)"))
    if args.ai_declare != "true":
        add(checks, "warn", "AI declaration", "not declared; declare AI content if applicable")

    if args.cover:
        ci = cover_info(args.cover)
        if ci and "error" not in ci:
            report["cover"] = ci
            ratio_ok = abs(ci["ratio"] - 16/9) < 0.02 or abs(ci["ratio"] - 4/3) < 0.02
            add(checks, "pass" if ratio_ok else "warn", "cover ratio",
                f"{ci['ratio']:.3f}" + ("" if ratio_ok else " (use 16:9 or 4:3)"))
            add(checks, "pass" if min(ci["width"], ci["height"]) >= 360 else "warn", "cover size",
                f"{ci['width']}x{ci['height']}")
        else:
            add(checks, "warn", "cover", (ci or {}).get("error", "could not read"))

    fails = sum(1 for c in checks if c["level"] == "fail")
    warns = sum(1 for c in checks if c["level"] == "warn")
    report["summary"] = {"pass": sum(1 for c in checks if c["level"] == "pass"), "warn": warns, "fail": fails}
    report["verdict"] = "FAIL" if fails else ("WARN" if warns else "PASS")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(f"{report['verdict']}  {os.path.basename(path)}")
    print(f"duration {duration:.1f}s  " + (f"{report['video']['width']}x{report['video']['height']} {report['video']['fps']}fps" if video else "no video"))
    if mean is not None:
        print(f"loudness mean {mean:.1f} dB  peak {peak if peak is not None else '?'} dB")
    print("")
    for c in checks:
        print(f"[{c['level'].upper():4}] {c['name']}: {c['detail']}")
    print("")
    print(f"summary: {report['summary']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
