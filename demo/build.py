"""Assemble demo/out/pala-alert-demo.mp4 (1920x1080, H.264 + AAC) and captions.srt from the recorded clips.

Each scene: video trimmed to the moment its content started, for as long as it was held; audio = narration
(+ the app's own Kajal alert voice where "Listen" was pressed), padded with silence to the clip length.
Usage: python demo/build.py
"""

import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
FF = imageio_ffmpeg.get_ffmpeg_exe()

spec = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
clips = json.loads((OUT / "clips.json").read_text(encoding="utf-8"))
AUDIO = OUT / "audio"
LIVE_SCENES = {"03-public", "04-volunteer", "07-india"}
DUR = json.loads((AUDIO / "durations.json").read_text(encoding="utf-8"))


def run(args):
    r = subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main():
    parts, srt, clock, n = [], [], 0.0, 0
    for scene in spec["scenes"]:
        sid = scene["id"]
        if sid not in clips:
            print("missing clip, skipped:", sid)
            continue
        c = clips[sid]
        length = c["held"]
        part = OUT / f"part-{sid}.mp4"
        # live app pages were recorded with a 1440x810 viewport (zoomed); the video frame is padded to 1920x1080
        crop = "crop=1440:810:0:0," if sid in LIVE_SCENES else ""
        inputs = ["-ss", str(c["offset"]), "-t", f"{length:.2f}", "-i", c["video"], "-i", str(AUDIO / f"{sid}.mp3")]
        amix = "[1:a]aresample=48000,apad[a1]"
        maps = "[a1]"
        if "kajal_at" in c:
            inputs += ["-i", str(AUDIO / "kajal-alert.mp3")]
            delay = int(c["kajal_at"] * 1000)
            amix += f";[2:a]aresample=48000,adelay={delay}|{delay},apad[a2];[a1][a2]amix=inputs=2:normalize=0[am]"
            maps = "[am]"
        run([*inputs, "-filter_complex",
             f"[0:v]{crop}scale=1920:1080:flags=lanczos,fps=30,format=yuv420p[v];{amix};{maps}atrim=0:{length:.2f}[a]",
             "-map", "[v]", "-map", "[a]", "-t", f"{length:.2f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
             str(part)])
        parts.append(part)
        # captions: same sentence timing as the on-screen caption bar
        sentences = re.findall(r"[^.!?;:]+[.!?;:]*", scene["text"])
        total = sum(len(s) for s in sentences) or 1
        acc = 0
        for i, s in enumerate(sentences):
            start = clock + acc / total * DUR[sid]
            acc += len(s)
            end = clock + acc / total * DUR[sid]
            n += 1
            srt.append(f"{n}\n{srt_time(start)} --> {srt_time(end)}\n{s.strip()}\n")
        clock += length
        print(f"{sid:18} {length:6.2f}s  (total {clock:6.1f}s)")
    listing = OUT / "parts.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    final = OUT / "pala-alert-demo.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(final)])
    (OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"wrote {final} ({final.stat().st_size / 1e6:.1f} MB, {clock:.1f}s)")
    if clock > 180:
        print("WARNING: longer than 3 minutes")


if __name__ == "__main__":
    main()
