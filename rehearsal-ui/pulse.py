"""Independent 10 ms windows of the selected PipeWire input."""
from array import array
from statistics import median
from collections import deque
import math

class Pulse:
    def __init__(self):
        self.frame = 0
        self.floor = 0
        self.hits = deque(maxlen=6)
        self.reading = dict(db=-90, bpm=None, quality="No signal")

    def feed(self, data):
        self.frame += 1
        samples = array("h", data)
        rms = math.sqrt(sum(x*x for x in samples)/len(samples))/32768
        db = round(20*math.log10(max(.000032, rms)))
        if self.hits and self.frame-self.hits[-1] > 150:
            self.hits.clear()
        if rms > max(.006, self.floor*2.1) and (not self.hits or self.frame-self.hits[-1]>=28):
            self.hits.append(self.frame)
        self.floor = max(rms, self.floor*.91)
        bpm = None
        quality = "Listening" if self.hits or db > -55 else "No signal"
        if len(self.hits)>=5:
            times = list(self.hits)
            gaps = [b-a for a,b in zip(times,times[1:])]
            mid = median(gaps)
            if 30 <= mid <= 120 and max(abs(i-mid) for i in gaps)<=max(2,mid*.08):
                bpm = round(6000*len(gaps)/sum(gaps))
                quality = "Steady" if len(gaps)==5 else "Likely"
            else:
                quality = "Uncertain"
        # Fast attack and 120 dB/s decay keep short hits visible between UI polls.
        self.reading = dict(db=max(db, round(self.reading["db"]-1.2)),bpm=bpm,quality=quality)

    def listen(self, stream):
        while data := stream.read(1920):
            if len(data)==1920:
                self.feed(data)
