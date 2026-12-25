"""Quiet weather sounds: seamlessly looping rain, and thunder that follows the lightning (pure Python synthesis)."""

from __future__ import annotations

from array import array
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import threading
import time

RATE = 44100
CHUNK = 2205                     # 50 ms
RAIN_SECONDS = 11.0
THUNDER_KINDS = 3
_CACHE_TAG = "amb1"
_PEAK = 32000.0


def _normalize(channels, peak):
    top = max(max(map(abs, ch)) for ch in channels) or 1.0
    out = array("h", [0]) * (2 * len(channels[0]))
    for i, ch in enumerate(channels):
        out[i::2] = array("h", [int(v * peak / top) for v in ch])
    return out


def synthesize_rain():
    """Seamless stereo rain loop: soft hiss, distant rumble and a few large drops."""
    n, fade = int(RAIN_SECONDS * RATE), int(1.2 * RATE)
    channels = []
    for side in (0, 1):
        rnd = random.Random(71 + side)
        noise = rnd.random
        lp1 = lp2 = hp = rumble = 0.0
        buf = [0.0] * (n + fade)
        for i in range(n + fade):
            w = noise() - 0.5
            lp1 += 0.42 * (w - lp1)          # soften the highs (~3.8 kHz)
            lp2 += 0.42 * (lp1 - lp2)
            hp += 0.045 * (lp2 - hp)         # separate the bass (~320 Hz)
            rumble += 0.020 * (w - rumble)
            buf[i] = (lp2 - hp) + 1.1 * rumble
        for _ in range(int(26 * (n + fade) / RATE)):   # drops falling on stone and leaves
            at, freq = rnd.randrange(0, n + fade - 1800), rnd.uniform(900.0, 3400.0)
            amp, decay = 0.10 * rnd.random() ** 3 + 0.012, rnd.uniform(140.0, 420.0)
            step = 2.0 * math.pi * freq / RATE
            for k in range(int(min(1800, 5.0 * RATE / decay))):
                buf[at + k] += amp * math.sin(step * k) * math.exp(-decay * k / RATE)
        for i in range(fade):                # crossfade the end into the start at equal power
            a = i / fade * math.pi / 2
            buf[i] = buf[i] * math.sin(a) + buf[n + i] * math.cos(a)
        channels.append(buf[:n])
    return _normalize(channels, _PEAK)


def synthesize_thunder(kind):
    """0: close and crackling, 1: medium, 2: rolling in from far away."""
    rnd = random.Random(500 + kind)
    seconds = (6.0, 6.8, 7.6)[kind]
    n = int(seconds * RATE)
    swells = [(0.0, (0.05, 0.22, 0.9)[kind], 1.0, (1.3, 1.1, 0.8)[kind])]
    t = 0.3
    while t < seconds - 2.4:
        swells.append((t, rnd.uniform(0.12, 0.45), rnd.uniform(0.25, 0.75) * math.exp(-0.28 * t), rnd.uniform(1.0, 2.2)))
        t += rnd.uniform(0.35, 0.95)
    env = []
    for i in range(0, n + 441, 441):         # envelope in 10 ms steps
        x = i / RATE
        v = 0.0
        for at, rise, amp, decay in swells:
            d = x - at
            if d > 0.0:
                v += amp * (d / rise if d < rise else math.exp(-decay * (d - rise)))
        env.append(v * min(1.0, (seconds - x) / 1.6) if x < seconds else 0.0)
    channels = []
    cutoff = (0.034, 0.022, 0.014)[kind]
    for side in (0, 1):
        noise = random.Random(900 + 10 * kind + side).random
        a = b = c = slow = crack = 0.0
        buf = [0.0] * n
        for i in range(n):
            w = noise() - 0.5
            a += cutoff * (w - a)
            b += cutoff * (a - b)
            slow += 0.0035 * (b - slow)      # drop the inaudible lowest band
            c += 0.10 * (w - c)
            j, frac = divmod(i, 441)
            e = env[j] + (env[j + 1] - env[j]) * frac / 441.0
            buf[i] = (b - slow) * e
            if kind < 2 and i < 0.9 * RATE:  # tearing sound of a close strike
                if i % 331 == 0:
                    crack = noise() ** 3
                buf[i] += c * crack * (0.16, 0.05)[kind] * math.exp(-4.2 * i / RATE) * min(1.0, i / 300.0)
        channels.append(buf)
    return _normalize(channels, _PEAK)


def mix_chunk(rain, pos, gain0, gain1, thunders):
    """Produce one chunk: rain loop + thunder in progress. thunders: [samples, position, gain]."""
    size = 2 * CHUNK
    part = rain[pos:pos + size]
    if len(part) < size:
        part += rain[:size - len(part)]
    mixed = []
    for q in range(5):                       # keep gain steps inaudible
        g = gain0 + (gain1 - gain0) * (q + 1) / 5.0
        mixed.extend([v * g for v in part[q * size // 5:(q + 1) * size // 5]])
    for item in thunders:
        data, at, gain = item
        seg = data[at:at + size]
        for i, v in enumerate(seg):
            mixed[i] += v * gain
        item[1] = at + size
    thunders[:] = [item for item in thunders if item[1] < len(item[0])]
    return array("h", [32767 if v > 32767 else -32767 if v < -32767 else int(v) for v in mixed])


class AmbiencePlayer:
    """A single audio stream; with no rain, neither a process nor a thread runs."""

    def __init__(self, cache_dir=None):
        if cache_dir is None:
            from .paths import cache_dir as private_dir      # here, because this file also runs on its own (see _load)
            cache_dir = private_dir("audio")
        self._cache = Path(cache_dir)
        self._cmd = self._detect()
        self._lock = threading.Lock()
        self._target = 0.0
        self._thunder_level = 0.0
        self._pending = []
        self._thread = None
        self._closed = False
        self._retry_at = 0.0

    @staticmethod
    def _detect():
        paplay, aplay = shutil.which("paplay"), shutil.which("aplay")
        if paplay:
            return [paplay, "--raw", "--format=s16le", f"--rate={RATE}", "--channels=2",
                    "--latency-msec=150", "--client-name=Frabjous"]
        if aplay:
            return [aplay, "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "-"]
        return None

    def set_levels(self, rain, thunder):
        """Target gains (0..1); the rain level changes smoothly."""
        with self._lock:
            self._target, self._thunder_level = rain, thunder
            if thunder <= 0.0:
                self._pending.clear()
            idle = self._thread is None or not self._thread.is_alive()
            if rain > 0.0 and idle and self._cmd and not self._closed and time.monotonic() >= self._retry_at:
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

    def thunder(self, kind, delay, gain):
        with self._lock:
            if self._thunder_level > 0.0:
                self._pending.append((time.monotonic() + delay, kind, gain))

    def close(self):
        self._closed = True

    def _load(self, name):
        path = self._cache / f"{_CACHE_TAG}_{name}.raw"
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.part")
            subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), name, str(tmp)], check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.replace(tmp, path)
        data = array("h")
        data.frombytes(path.read_bytes())
        return data

    def _run(self):
        proc = None
        try:
            rain = self._load("rain")
            claps = [self._load(f"thunder{k}") for k in range(THUNDER_KINDS)]
            proc = subprocess.Popen(self._cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, bufsize=0)
            try:
                import fcntl
                fcntl.fcntl(proc.stdin, 1031, 16384)     # F_SETPIPE_SZ: keep thunder in step with the lightning
            except (ImportError, OSError):
                pass
            pos, gain, playing = 0, 0.0, []
            while not self._closed:
                now = time.monotonic()
                with self._lock:
                    target, level = self._target, self._thunder_level
                    due = [p for p in self._pending if p[0] <= now]
                    self._pending = [p for p in self._pending if p[0] > now]
                playing += [[claps[k], 0, g * level] for _at, k, g in due]
                if level <= 0.0:
                    for item in playing:
                        item[2] *= 0.8
                # Slow to build up, quick to fall silent
                nxt = gain + (target - gain) * (0.12 if target <= 0.0 else 0.03)
                if target <= 0.0 and nxt < 0.0004:
                    break
                proc.stdin.write(mix_chunk(rain, pos, gain, nxt, playing).tobytes())
                pos, gain = (pos + 2 * CHUNK) % len(rain), nxt
        except Exception:
            self._retry_at = time.monotonic() + 10.0     # do not disturb the scene if there is no sound server
        finally:
            if proc is not None:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
                if self._closed:
                    proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    what, out = sys.argv[1], Path(sys.argv[2])
    pcm = synthesize_rain() if what == "rain" else synthesize_thunder(int(what[-1]))
    out.write_bytes(pcm.tobytes())
