"""Stereo call recording aligned to the moment the call connected, as heard on the line.

Left  = caller. Frames arrive in real time; each is placed at max(running cursor, arrival - frame length),
        so a steady stream stays contiguous and a gap in the stream stays a gap.
Right = Ria. Audio is sent faster than real time and the caller plays it in real time, so each chunk is
        placed at the playback cursor: max(cursor, now). On `clear` everything after "now" is dropped,
        which is exactly what the caller stopped hearing.

Also runs a small energy VAD on the caller channel so transcript turns get real start/end times.
"""
import wave
from pathlib import Path

import numpy as np

RATE = 16000
VAD_RMS = 600          # int16 RMS above which a 20 ms window counts as speech
VAD_HANGOVER_MS = 400  # silence shorter than this doesn't end a voiced segment


class Recorder:
    def __init__(self):
        self.left = bytearray()
        self.left_cursor = 0                 # samples
        self.right: list[list] = []          # [start_sample, np.int16 array]
        self.play_cursor = 0                 # samples
        self.voiced: list[list[int]] = []    # caller speech segments [start_ms, end_ms]
        self._vad_tail = np.zeros(0, dtype=np.int16)

    # ---- caller ----
    def caller(self, pcm: bytes, now_ms: float):
        n = len(pcm) // 2
        if n == 0:
            return
        start = max(self.left_cursor, int(now_ms * RATE / 1000) - n)
        if start > self.left_cursor:
            self.left.extend(b"\x00\x00" * (start - self.left_cursor))
        self.left.extend(pcm[: n * 2])
        self.left_cursor = start + n
        self._vad(np.frombuffer(pcm[: n * 2], dtype=np.int16), start)

    def _vad(self, samples: np.ndarray, start: int):
        win = RATE // 50  # 20 ms
        buf = np.concatenate([self._vad_tail, samples])
        base = start - len(self._vad_tail)
        usable = len(buf) // win * win
        for i in range(0, usable, win):
            w = buf[i:i + win].astype(np.float32)
            if np.sqrt(np.mean(w * w)) < VAD_RMS:
                continue
            t0 = (base + i) * 1000 // RATE
            t1 = (base + i + win) * 1000 // RATE
            if self.voiced and t0 - self.voiced[-1][1] <= VAD_HANGOVER_MS:
                self.voiced[-1][1] = t1
            else:
                self.voiced.append([t0, t1])
        self._vad_tail = buf[usable:]

    def caller_speech_between(self, after_ms: float, before_ms: float) -> tuple[int, int] | None:
        segs = [s for s in self.voiced if s[1] > after_ms and s[0] < before_ms]
        return (segs[0][0], segs[-1][1]) if segs else None

    # ---- agent ----
    def agent(self, pcm16k: np.ndarray, now_ms: float) -> tuple[int, int]:
        """Schedule Ria's audio; returns its (start_ms, end_ms) on the line."""
        start = max(self.play_cursor, int(now_ms * RATE / 1000))
        self.right.append([start, pcm16k])
        self.play_cursor = start + len(pcm16k)
        return start * 1000 // RATE, self.play_cursor * 1000 // RATE

    def clear(self, now_ms: float) -> int:
        """Caller was told to drop unplayed audio: cut Ria's track at now. Returns cut time in ms."""
        cut = int(now_ms * RATE / 1000)
        kept = []
        for start, arr in self.right:
            if start >= cut:
                continue
            kept.append([start, arr[: cut - start]] if start + len(arr) > cut else [start, arr])
        self.right = kept
        self.play_cursor = min(self.play_cursor, cut)
        return cut * 1000 // RATE

    def playback_end_ms(self) -> int:
        return self.play_cursor * 1000 // RATE

    # ---- output ----
    def write_wav(self, path: Path, duration_ms: float):
        n = max(int(duration_ms * RATE / 1000), self.left_cursor, self.play_cursor)
        left = np.zeros(n, dtype=np.int16)
        lsrc = np.frombuffer(bytes(self.left), dtype=np.int16)
        left[: len(lsrc)] = lsrc[:n]
        right = np.zeros(n, dtype=np.int16)
        for start, arr in self.right:
            end = min(n, start + len(arr))
            if end > start:
                right[start:end] = arr[: end - start]
        stereo = np.stack([left, right], axis=1)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(stereo.tobytes())
