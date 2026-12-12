"""Local PipeWire capture and wet-only playback for Magenta."""
from array import array
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import uuid
from pulse import Pulse


def _graph():
    try:
        return json.loads(subprocess.check_output(["pw-dump"], timeout=4, stderr=subprocess.DEVNULL))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError("Cannot reach PipeWire. Check that your audio service is running.") from error


def devices():
    graph = _graph()
    result = {"inputs": [], "outputs": []}
    for obj in graph:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj.get("info", {}).get("props", {})
        group = {"Audio/Source": "inputs", "Audio/Sink": "outputs"}.get(props.get("media.class"))
        ident = str(props.get("object.serial", ""))
        if group and ident.isascii() and ident.isdecimal():
            label = props.get("node.description") or props.get("node.nick") or props.get("node.name") or ident
            result[group].append(dict(id=ident, label=label))
    for nodes in result.values():
        nodes.sort(key=lambda node: (node["label"].casefold(), int(node["id"])))
    return result


def cat(mode, ident, fmt, tag):
    props = json.dumps({"node.name": "magenta." + tag + "." + mode,
                        "node.dont-reconnect": True, "node.dont-fallback": True,
                        "node.dont-move": True, "node.autoconnect": True,
                        "stream.capture.sink": False, "target.object": ident})
    # Older PipeWire reads and writes raw PCM implicitly when the filename is "-".
    helptext = subprocess.run(["pw-cat", "--help"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=3).stdout
    raw = ["--raw"] if b"--raw" in helptext else []
    return ["pw-cat", mode, "--target", ident, "--rate", "48000", "--channels", "2",
            "--format", fmt, *raw, "--latency", "10ms", "--properties", props, "-"]


def _route(tag, inputid, outputid):
    graph = _graph()
    streams, selected = {}, {}
    for obj in graph:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj.get("info", {}).get("props", {})
        label = props.get("node.name")
        if label == "magenta." + tag + "-meter.--record":
            streams["meter"] = obj["id"]
        if label in ("magenta." + tag + ".--record", "magenta." + tag + ".--playback"):
            streams[label.rsplit(".", 1)[-1]] = obj["id"]
        ident = str(props.get("object.serial", ""))
        if ident in (inputid, outputid):
            selected[ident] = obj["id"]
    if len(selected) != 2:
        raise RuntimeError("An audio device disconnected. Select devices and start again.")
    links = [obj.get("info", {}) for obj in graph if obj.get("type") == "PipeWire:Interface:Link"]
    sources = {link.get("output-node-id") for link in links
               if "--record" in streams and link.get("input-node-id") == streams["--record"]}
    sinks = {link.get("input-node-id") for link in links
             if "--playback" in streams and link.get("output-node-id") == streams["--playback"]}
    meters = {link.get("output-node-id") for link in links
              if "meter" in streams and link.get("input-node-id") == streams["meter"]}
    if (meters - {selected[inputid]}) or (sources - {selected[inputid]}) or (sinks - {selected[outputid]}):
        raise RuntimeError("PipeWire linked the stream to an unselected device. Playback was muted.")
    return bool(sources and sinks and meters)


class Live:
    devices = staticmethod(devices)

    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.worker = None
        self.pulse = Pulse()
        self.halt = None
        self.procs = []
        self._state = "idle"
        self._muted = True
        self._level = .15
        self._message = "Choose audio input and playback output."

    def status(self):
        with self.lock:
            return dict(state=self._state, muted=self._muted,
                        level=self._level, message=self._message, **self.pulse.reading)

    def start(self, inputid, outputid, args):
        if sys.byteorder != "little":
            raise RuntimeError("The current Vulkan stream requires little-endian PCM.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("A live session is already active or still stopping.")
            endpoints = devices()
            if any(not any(n["id"] == v for n in endpoints[k])
                   for k, v in (("inputs", inputid), ("outputs", outputid))):
                raise ValueError("Select a currently connected input and output.")
            self._state = "starting"
            self._muted = True
            self._message = "Verifying the model, preparing weights and timing 50 blocks. Input stays closed until ready."
            self.halt = threading.Event()
            self.procs = []
            self.last_frame = None
            self.pulse = Pulse()
            self.worker = threading.Thread(target=self._run,
                                           args=(inputid, outputid, list(args)), daemon=True)
            self.worker.start()

    def mute(self, value):
        with self.lock:
            if not value and self._state != "running":
                raise RuntimeError("Wait for the live return before unmuting.")
            self._muted = bool(value)

    def level(self, value):
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Level must be between 0 and 1.")
        with self.lock:
            self._level = value

    @staticmethod
    def _kill(procs):
        for proc in reversed(procs):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def stop(self):
        with self.lock:
            self._muted = True
            if self.halt:
                self.halt.set()
            self._kill(self.procs)
            worker = self.worker
            self._state = "stopping"
            self._message = "Releasing audio and model…"
        if worker:
            worker.join(timeout=7)
            if worker.is_alive():
                raise RuntimeError("Still releasing audio. Retry Stop.")
        with self.lock:
            self.pulse = Pulse()
            self._state = "idle"
            self._message = "Audio released · model unloaded."

    def _spawn(self, command, **kwargs):
        with self.lock:
            if self.halt.is_set():
                raise RuntimeError("Stopped.")
            proc = subprocess.Popen(command, cwd=self.root, start_new_session=True, **kwargs)
            self.procs.append(proc)
            return proc

    def _watch(self, tag, inputid, outputid, first_frame, routed):
        deadline = time.monotonic() + 45
        while not self.halt.wait(.65):
            reason = ""
            try:
                valid = _route(tag, inputid, outputid)
                if valid:
                    routed.set()
                elif routed.is_set():
                    reason = "An audio connection was lost. Start again to reconnect."
            except RuntimeError as error:
                reason = str(error)
            with self.lock:
                if self.halt.is_set():
                    return
                if not reason and any(p.poll() is not None for p in self.procs):
                    reason = "PipeWire or the Vulkan model stopped. Check the rehearsal log."
                if not reason and not first_frame.is_set() and time.monotonic() > deadline:
                    reason = "No processed audio arrived. Check that the input is active and retry."
                if not reason and self.last_frame is not None and time.monotonic() - self.last_frame > 6:
                    reason = "The audio stream stalled. Playback was muted."
                if reason:
                    self._error(reason)
                    return

    def _error(self, reason):
        with self.lock:
            if self.halt.is_set():
                return
            self._muted = True
            self._state = "error"
            self._message = reason
            self.halt.set()
            self._kill(self.procs)

    def _run(self, inputid, outputid, args):
        first = threading.Event()
        routed = threading.Event()
        watcher = meter = None
        try:
            tag = uuid.uuid4().hex[:8]
            from gpu import check
            model=check(self,args)
            try:
                capture=self._spawn(cat("--record", inputid, "s16", tag),stdout=model.stdin)
            finally:
                model.stdin.close()
            playback = self._spawn(cat("--playback", outputid, "f32", tag), stdin=subprocess.PIPE,
                                   bufsize=0, pipesize=4096)
            # A parallel, pinned reader never sits between capture and inference.
            tap = self._spawn(cat("--record", inputid, "s16", tag+"-meter"), stdout=subprocess.PIPE)
            meter = threading.Thread(target=self.pulse.listen, args=(tap.stdout,), daemon=True)
            meter.start()
            watcher = threading.Thread(target=self._watch,
                                       args=(tag, inputid, outputid, first, routed),
                                       daemon=True)
            watcher.start()
            # A loop iteration holds at most 120 frames (2.5 ms). Blocking pipes
            # apply backpressure; no application queue, files, or dry playback.
            anchor = None
            total = 0
            gain = 0.0
            while not self.halt.is_set():
                pcm = model.stdout.read(960)
                if not pcm:
                    raise RuntimeError("The Vulkan model ended the live stream. Check the rehearsal log.")
                if len(pcm) % 8:
                    raise RuntimeError("The Vulkan model returned incomplete stereo PCM.")
                samples = array("f", pcm)
                if any(not math.isfinite(x) for x in samples):
                    raise RuntimeError("The Vulkan model returned invalid PCM. Playback was muted.")
                with self.lock:
                    if self.halt.is_set():
                        break
                    if routed.is_set() and not first.is_set():
                        first.set()
                        self._state = "running"
                        self._message = "Live · "+self.timing+" · generated return only."
                    target = 0.0 if self._muted else self._level
                    if first.is_set():
                        self.last_frame = time.monotonic()
                if target == 0:
                    gain = 0.0
                    out = bytes(len(pcm))
                else:
                    gain = min(target, gain + .05)
                    out = array("f", (max(-1.0, min(1.0, x)) * gain for x in samples)).tobytes()
                now=time.monotonic()
                if first.is_set():
                    if anchor is None: anchor=now
                    total+=len(out)
                    elapsed=now-anchor
                    if elapsed>=4:
                        if total/(48000*8)<elapsed-.10:
                            raise RuntimeError("Processing fell behind real time. Audio and model released.")
                        total=0
                        anchor=now
                playback.stdin.write(out)
                playback.stdin.flush()
        except (OSError, RuntimeError) as error:
            self._error(str(error))
        finally:
            if meter:
                meter.join(timeout=1)
            if watcher:
                watcher.join(timeout=5)
            with self.lock:
                self._kill(self.procs)
                for p in self.procs:
                    for f in (p.stdin, p.stdout):
                        if f:
                            f.close()
                    p.wait()
                self.procs.clear()

