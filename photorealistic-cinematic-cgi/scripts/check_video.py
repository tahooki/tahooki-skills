#!/usr/bin/env python3
"""Decode the first non-cover video stream and check a constant-rate deliverable."""
import argparse
from collections import deque
from fractions import Fraction
from pathlib import Path
import re
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--size", default="3840x2160", help="WIDTHxHEIGHT")
    parser.add_argument("--fps", type=Fraction, default=Fraction(24), help="24 or 24000/1001")
    parser.add_argument("--frames", type=int, help="expected total number of frames")
    args = parser.parse_args()
    if not args.video.is_file() or args.fps <= 0 or (args.frames is not None and args.frames <= 0):
        parser.error("Supply a local video file and positive targets.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            parser.error("Requires ffmpeg on PATH or imageio-ffmpeg.")
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-xerror", "-i",
           str(args.video.resolve()), "-map", "0:V:0", "-an", "-vf", "showinfo=checksum=0",
           "-fps_mode", "passthrough", "-f", "null", "-"]
    sizes, errors, tail = set(), set(), deque(maxlen=6)
    count = 0
    tick = first = previous = None
    period = 1 / args.fps
    with subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True, errors="replace") as proc:
        for line in proc.stderr:
            if "Parsed_showinfo" not in line:
                tail.append(line.strip())
                continue
            if "config in time_base:" in line:
                tick = Fraction(line.split("time_base:")[1].split(",")[0].strip())
                continue
            if not re.search(r'\bn:\s*\d+', line):
                continue
            fields = re.search(r'\bpts:\s*(-?\d+).*?\bs:(\d+x\d+)', line)
            if not fields or not tick:
                errors.add("Missing frame size or presentation timestamp")
                continue
            pts = int(fields[1]) * tick
            sizes.add(fields[2])
            if first is None:
                first = pts
            # Allow rounding to a container clock tick, never a missing frame.
            tolerance = min(tick, period / 4)
            if previous is not None and pts <= previous:
                errors.add("Non-increasing timestamps")
            if abs(pts - first - count * period) > tolerance:
                errors.add(f"Presentation times diverge from {args.fps} fps")
            duration = re.search(r'\bduration:\s*(\d+)', line)
            if duration and int(duration[1]) and abs(int(duration[1]) * tick - period) > tolerance:
                errors.add("Frame duration differs from target")
            previous = pts
            count += 1
    if proc.returncode:
        errors.add("Decode failed\n" + "\n".join(tail))
    if not count:
        errors.add("No timed frames decoded")
    if sizes != {args.size}:
        errors.add(f"Expected {args.size}")
    if args.frames is not None and count != args.frames:
        errors.add(f"Expected {args.frames} frames")
    print(f"Decoded {count} frames, {', '.join(sorted(sizes))}, target {args.fps} fps")
    if errors:
        print("\n".join(sorted(errors)), file=sys.stderr)
        return 1
    print(f"PASS  {float(count * period):.4f} s at target cadence")
    return 0


if __name__ == "__main__":
    sys.exit(main())
