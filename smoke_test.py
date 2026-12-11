#!/usr/bin/env python3
"""Run and inspect short generation and accompaniment jobs on Vulkan."""

import argparse
from array import array
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave

RUNNER = Path(__file__).resolve().with_name("mrt3")
RATE = 48000
INPUT_FRAMES = 2 * RATE
FRAME = 1920


def write_fixture(path):
    # A quiet, pulsed chord. Keep this fixture independent of the model.
    samples = array("h")
    for i in range(INPUT_FRAMES):
        t = i / RATE
        envelope = math.exp(-7 * (t % 0.5))
        chord = sum(math.sin(2 * math.pi * hz * t) for hz in (130.81, 164.81, 196))
        samples.append(round(2400 * envelope * chord))
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())


def inspect(path, frames, stream_pcm=None):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
        "stream=sample_rate,channels", "-of", "json", path,
    ])
    stream = json.loads(result)["streams"][0]
    if int(stream["sample_rate"]) != RATE or stream["channels"] != 2:
        raise RuntimeError(f"{path.name} is not 48 kHz stereo")
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", path, "-c:a", "pcm_f32le", "-f", "f32le", "-",
    ])
    if stream_pcm is not None and stream_pcm.read_bytes() != pcm:
        raise RuntimeError("live PCM and the final WAV differ")
    samples = array("f", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) != 2 * frames:
        raise RuntimeError(f"{path.name} has {len(samples) // 2} frames, expected {frames}")
    if any(not math.isfinite(value) for value in samples):
        raise RuntimeError(f"{path.name} contains non-finite samples")
    peak = max(map(abs, samples))
    if peak <= 1e-6:
        raise RuntimeError(f"{path.name} is silent")
    return peak


def run_job(directory, name, args, frames, device, vram, stream=False):
    path = directory / f"{name}.wav"
    baseline = peak_vram = int(vram.read_text()) if vram else None
    started = time.monotonic()
    stream_pcm = directory / f"{name}.f32le" if stream else None
    command = [RUNNER, *args, "--device", str(device), "--out", path]
    if stream:
        command.append("--stream-pcm")
    with open(stream_pcm or "/dev/null", "wb") as audio:
        peak_vram = watch_job(command, vram, peak_vram, audio if stream else None)
    elapsed = time.monotonic() - started
    peak = inspect(path, frames, stream_pcm)
    print(f"{name}: {frames / RATE:.2f}s, peak amplitude {peak:.5f}, cold wall {elapsed:.2f}s")
    if vram:
        mib = 1024 ** 2
        print(f"  whole-device VRAM: baseline {baseline / mib:.0f} MiB, "
              f"sampled peak {peak_vram / mib:.0f} MiB")


def watch_job(command, vram, peak_vram, stdout):
    with subprocess.Popen(command, stdout=stdout) as job:
        try:
            while job.poll() is None:
                if vram:
                    peak_vram = max(peak_vram, int(vram.read_text()))
                time.sleep(0.05)
        finally:
            if job.poll() is None:
                job.terminate()
        if job.returncode:
            raise RuntimeError(f"runner exited with status {job.returncode}")
    return peak_vram


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", type=int, default=0, help="Vulkan device index")
    parser.add_argument("--vram-used", type=Path, help="Optional AMD mem_info_vram_used sysfs path")
    parser.add_argument("--output-root", type=Path, default=RUNNER.parent / "smoke-output")
    args = parser.parse_args()
    args.output_root.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="run-", dir=args.output_root))
    fixture = directory / "fixture.wav"
    write_fixture(fixture)
    print(f"Smoke output directory: {directory}", flush=True)
    run_job(directory, "generated", ["generate", "--seconds", "2", "--prompt", "jazz piano"],
            INPUT_FRAMES, args.device, args.vram_used)
    run_job(directory, "accompaniment",
            ["accompany", fixture, "--prompt", "acoustic drums", "--role", "drums"],
            INPUT_FRAMES - FRAME, args.device, args.vram_used, stream=True)


if __name__ == "__main__":
    main()
