"""Narration with Amazon Polly (generative voice) -> demo/out/audio/<scene>.mp3 and durations.json.

Also fetches one real Hindi alert sentence spoken by Kajal (the app's own voice) for scene 3.
Usage: python demo/voice.py [--profile bharathG]
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import boto3
import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "audio"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def duration(path: Path) -> float:
    err = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def main(profile: str) -> None:
    spec = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    polly = boto3.Session(profile_name=profile, region_name="us-east-1").client("polly")
    OUT.mkdir(parents=True, exist_ok=True)
    durations = {}
    for scene in spec["scenes"]:
        audio = polly.synthesize_speech(Text=scene["text"], VoiceId=spec["voice"], Engine=spec["engine"],
                                        OutputFormat="mp3", SampleRate="24000")["AudioStream"].read()
        path = OUT / f"{scene['id']}.mp3"
        path.write_bytes(audio)
        durations[scene["id"]] = round(duration(path), 2)
        print(f"{scene['id']:18} {durations[scene['id']]:6.2f}s  {len(scene['text'].split())} words")
    # the app's own alert voice, for the moment the "Listen" button is pressed in scene 3
    kajal = polly.synthesize_speech(
        Text="गुलमर्ग में आज रात पाले का ख़तरा है। रात 9 बजे से पहले हल्की सिंचाई करें।",
        VoiceId="Kajal", Engine="neural", LanguageCode="hi-IN", OutputFormat="mp3", SampleRate="24000")
    (OUT / "kajal-alert.mp3").write_bytes(kajal["AudioStream"].read())
    durations["kajal-alert"] = round(duration(OUT / "kajal-alert.mp3"), 2)
    (OUT / "durations.json").write_text(json.dumps(durations, indent=1), encoding="utf-8")
    total = sum(v for k, v in durations.items() if k != "kajal-alert")
    print(f"total narration {total:.1f}s")


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[args.index("--profile") + 1] if "--profile" in args else "bharathG")
