#!/usr/bin/env python3
"""Exercise selected virtual PipeWire endpoints and actual Vulkan; no hardware audio."""
import array
import contextlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

DIR = Path(__file__).resolve().parent
PORT = 4196
URL = f"http://127.0.0.1:{PORT}"


def api(path, *, post=None, code=200):
    request = urllib.request.Request(URL + path, data=b"" if post else None,
                                      headers={"Origin": URL,
                                               "Content-Type": "application/octet-stream"} if post else {})
    try:
        with urllib.request.urlopen(request, timeout=14) as reply:
            assert reply.status == code, (reply.status, code)
            raw = reply.read()
            return json.loads(raw) if reply.headers.get_content_type() == "application/json" else raw
    except urllib.error.HTTPError as error:
        assert error.code == code, (error.code, code, error.read())


def wait_for(fn, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except (OSError, KeyError, StopIteration):
            pass
        time.sleep(0.25)
    raise TimeoutError("Timed out waiting for expected result.")


def main():
    unique = f"magenta-qa-{os.getpid()}"
    with contextlib.ExitStack() as stack:
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="magenta-qa-")))
        log = stack.enter_context((directory / "service.log").open("w+b"))
        def spawn(args, **kwargs):
            result = subprocess.Popen(args, start_new_session=True, **kwargs)
            def close():
                if result.poll() is None:
                    os.killpg(result.pid, signal.SIGTERM)
                    try:
                        result.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(result.pid, signal.SIGKILL)
                        result.wait()
            stack.callback(close)
            return result
        def virtual(side):
            base = unique + "-" + side
            return spawn([
                "pw-loopback", "-n", base, "-i",
                "{{ media.class=Audio/Sink node.name={} node.description={} node.autoconnect=false }}".format(base+"-sink",base+"-sink"),
                "-o",
                "{{ media.class=Audio/Source node.name={} node.description={} node.autoconnect=false }}".format(base+"-source",base+"-source"),
            ], stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        ing = virtual("in")
        virtual("out")
        spawn(["python3", str(DIR / "server.py"), "--port", str(PORT)], stdout=log, stderr=log,
              stdin=subprocess.DEVNULL)
        try:
            assert wait_for(lambda: api("/health")) == b"magenta-rehearsal-v1"
            api("/api/live/start?input=0&output=0&bass=0", post=True, code=400)
            def serial(name):
                listing = json.loads(subprocess.check_output(["pw-dump"]))
                return str(next(x["info"]["props"]["object.serial"] for x in listing
                                if x.get("info", {}).get("props", {}).get("node.name") == unique + "-" + name))
            input_id = wait_for(lambda: serial("in-source"))
            input_feeder = wait_for(lambda: serial("in-sink"))
            output_id = wait_for(lambda: serial("out-sink"))
            output_capture = wait_for(lambda: serial("out-source"))
            listing = api("/api/devices")
            assert input_id in [str(x["id"]) for x in listing["inputs"]], listing
            assert output_id in [str(x["id"]) for x in listing["outputs"]], listing
            sample = array.array("h")
            for i in range(48000 * 4):
                t = i / 48000
                x = int(1300 * math.exp(-4 * (t % 0.5)) * (math.sin(t * math.tau * 220) +
                        0.32 * math.sin(t * math.tau * 329.63)))
                sample.extend([x, x])
            feed = spawn(["bash", "-c",
                'while true; do cat -- "$1"; done | pw-cat -p --raw --target "$2" --properties "{ node.dont-fallback=true node.dont-reconnect=true }" --rate 48000 --channels 2 --format s16 -',
                "--", str(directory / "fixture.raw"), input_feeder], stdout=log, stderr=log,
                stdin=subprocess.DEVNULL) if (directory / "fixture.raw").write_bytes(sample.tobytes()) else None
            query = urllib.parse.urlencode({"input": input_id, "output": output_id, "bass": 1,
                                            "drums": 1, "style": "warm acoustic groove"})
            start = api("/api/live/start?" + query, post=True)
            assert start["muted"], start
            def running():
                status = api("/api/live/status")
                assert status["state"] != "error", status
                return status if status["state"] == "running" else None
            print("running", wait_for(running, 40), flush=True)
            def capture(name):
                path = directory / (name + ".f32")
                with path.open("wb") as audio:
                    test = subprocess.run(["timeout", "-s", "TERM", "2.5", "pw-cat", "-r", "--raw", "--target", output_capture,
                                    "--rate","48000","--channels","2","--format","f32",
                                    "--properties","{ node.dont-fallback=true node.dont-reconnect=true }","-"], stdout=audio, stderr=log,
                                    stdin=subprocess.DEVNULL, timeout=8)
                    assert test.returncode in (0, 124), test.returncode
                samples = array.array("f", path.read_bytes())
                assert len(samples) > 48000, len(samples)
                return max(map(abs, samples))
            initial = capture("initial-mute")
            api("/api/live/mute?muted=0", post=True)
            audible = capture("armed")
            api("/api/live/mute?muted=1", post=True)
            # Give already-queued PipeWire audio its bounded drain before measuring.
            time.sleep(0.35)
            muted = capture("manual-mute")
            assert initial < 0.00001 and audible > 0.0001 and muted < 0.00001, (initial, audible, muted)
            print("wet signal: initial, unmuted, remuted", initial, audible, muted, flush=True)
            os.killpg(feed.pid, signal.SIGTERM)
            ing.terminate()
            def faulted():
                status = api("/api/live/status")
                return status if status["state"] == "error" else None
            print("endpoint removal", wait_for(faulted, 10), flush=True)
            print("stop", api("/api/live/stop", post=True), flush=True)
        except Exception:
            print((directory / "service.log").read_text(errors="replace")[-5000:], flush=True)
            raise


if __name__ == "__main__":
    main()
