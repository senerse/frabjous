"""Pure Python WAV synthesizer and player for Westminster / ding-dong / tick-tock sounds."""

from array import array
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import wave

SAMPLE_RATE = 44100
_CACHE_TAG = "v5"
FIRST_GONG = 3.6         # time of the first strike when "count the hour" is on (shared with rabbit.py)
GONG_STEP = 1.15

CHIME_STYLES = (
    ("vintage", "Antique Grandfather Clock"),
    ("mantel", "Mantel Clock"),
    ("cuckoo", "Cuckoo Clock"),
    ("tubular", "Tubular Doorbell"),
    ("wonderland", "Wonderland (Music Box)"),
    ("ding_dong", "Classic Ding-Dong"),
    ("cathedral", "Cathedral Bell"),
    ("crystal", "Crystal Bell"),
    ("westminster", "Westminster"),
)
VALID_CHIME_STYLES = tuple(k for k, _ in CHIME_STYLES)

# Timbre: (ratio, weight, decay) partials; a bell body is slightly inharmonic
_TIMBRES = {
    # Coiled gong wire: metallic, slightly cracked; wooden pipe: almost a pure tone; hanging tube: bright and long
    "coil": ((1.0, 1.0, 1.1), (1.006, 0.6, 1.2), (1.51, 0.42, 1.6), (2.24, 0.36, 2.1), (3.13, 0.22, 3.2),
             (4.31, 0.14, 4.6), (5.72, 0.08, 7.0)),
    "pipe": ((1.0, 1.0, 1.2), (2.0, 0.10, 2.0), (3.0, 0.16, 2.4)),
    "tube": ((1.0, 0.55, 0.8), (2.0, 1.0, 0.9), (2.004, 0.5, 1.0), (3.01, 0.55, 1.4), (4.17, 0.30, 2.2), (5.43, 0.14, 3.6)),
    # Brass rod struck by a hammer: two close fundamentals beat slowly, the highs die away quickly
    "rod": ((0.5, 0.22, 0.9), (1.0, 1.0, 0.72), (1.0035, 0.75, 0.80), (2.01, 0.34, 1.5), (2.76, 0.30, 2.3),
            (4.07, 0.12, 4.5), (5.40, 0.13, 6.5), (8.93, 0.05, 13.0)),
    "bell": ((0.5, 0.30, 0.9), (1.0, 1.0, 1.3), (1.003, 0.5, 1.4), (1.19, 0.22, 2.0), (2.0, 0.45, 2.4),
             (2.52, 0.16, 3.4), (3.01, 0.14, 4.4), (4.1, 0.08, 6.5)),
    "deep": ((0.5, 0.65, 0.55), (1.0, 1.0, 0.8), (1.004, 0.6, 0.85), (1.2, 0.38, 1.1), (1.5, 0.20, 1.5),
             (2.0, 0.42, 1.7), (2.67, 0.16, 2.8), (4.0, 0.07, 5.0)),
    "box": ((1.0, 1.0, 2.1), (2.001, 0.28, 3.2), (3.93, 0.14, 7.0), (6.2, 0.06, 14.0)),
    "glass": ((1.0, 1.0, 1.7), (1.002, 0.6, 1.8), (2.76, 0.30, 3.2), (5.4, 0.10, 6.5)),
}

# Trumpeter Guard: the guard in the scene blows these same notes (herald.py)
FANFARE = (
    (0.00, 392.00, 0.30, 0.80), (0.36, 392.00, 0.12, 0.70), (0.50, 392.00, 0.12, 0.72), (0.66, 523.25, 0.42, 0.88),
    (1.14, 659.26, 0.30, 0.90), (1.50, 523.25, 0.13, 0.76), (1.66, 659.26, 0.13, 0.82), (1.82, 783.99, 1.55, 1.0))

# Style: (timbre, ((time, frequency, duration, loudness), ...)); accents at 0.0 and 1.0 s match the rope pulls
_MELODIES = {
    "herald": ("brass", FANFARE),
    "mantel": ("coil", ((0.0, 392.00, 3.2, 0.9), (1.0, 293.66, 4.4, 1.0))),
    "cuckoo": ("pipe", ((0.0, 783.99, 0.42, 0.9), (0.38, 622.25, 0.55, 1.0), (1.0, 783.99, 0.42, 0.9), (1.38, 622.25, 0.60, 1.0))),
    "tubular": ("tube", ((0.0, 329.63, 3.4, 0.9), (1.0, 261.63, 4.6, 1.0))),
    # Two rods at once on every strike: the "bim-bam" of old parlour clocks
    "vintage": ("rod", (
        (0.0, 311.13, 4.2, 1.0), (0.012, 466.16, 3.2, 0.42), (1.0, 233.08, 5.4, 1.0), (1.014, 349.23, 4.0, 0.45))),
    "ding_dong": ("bell", ((0.0, 659.26, 2.6, 0.9), (1.0, 523.25, 3.4, 1.0))),
    "cathedral": ("deep", ((0.0, 196.00, 4.0, 0.9), (1.0, 146.83, 5.0, 1.0))),
    "wonderland": ("box", (
        (0.0, 783.99, 2.2, 1.0), (0.0, 392.00, 2.6, 0.5), (0.25, 987.77, 1.8, 0.6), (0.5, 1174.66, 1.8, 0.7),
        (0.75, 987.77, 1.6, 0.5), (1.0, 1318.51, 2.4, 1.0), (1.0, 329.63, 2.6, 0.5), (1.5, 1174.66, 2.0, 0.6),
        (1.75, 880.00, 2.0, 0.55), (2.1, 987.77, 2.2, 0.6), (2.5, 783.99, 3.2, 0.9), (2.5, 392.00, 3.2, 0.5))),
    "crystal": ("glass", (
        (0.0, 1046.50, 2.6, 0.9), (0.12, 1318.51, 2.2, 0.5), (0.24, 1567.98, 2.2, 0.45),
        (1.0, 783.99, 3.2, 1.0), (1.12, 1046.50, 2.6, 0.5), (1.24, 1318.51, 2.6, 0.4))),
    "westminster": ("bell", (
        (0.0, 659.26, 2.2, 0.9), (0.5, 523.25, 2.2, 0.85), (1.0, 587.33, 2.2, 0.9), (1.5, 392.00, 3.6, 1.0))),
}


def _add_note(mix, start, freq, duration, amp, timbre):
    first = int(start * SAMPLE_RATE)
    n = int(duration * SAMPLE_RATE)
    if first + n > len(mix):
        mix.extend([0.0] * (first + n - len(mix)))
    # A trumpet is blown, a bell is struck
    attack, release = int((0.030 if timbre == "pipe" else 0.004) * SAMPLE_RATE), int(0.25 * SAMPLE_RATE)
    for ratio, weight, decay in _TIMBRES[timbre]:
        if freq * ratio > 12000:
            continue
        # Recurrence for a decaying sine: much faster than calling exp/sin for every sample
        w = 2.0 * math.pi * freq * ratio / SAMPLE_RATE
        r = math.exp(-decay / SAMPLE_RATE)
        c1, c2 = 2.0 * r * math.cos(w), -r * r
        y1, y2 = 0.0, -amp * weight * math.sin(w) / r
        for i in range(n):
            g = i / attack if i < attack else ((n - i) / release if i > n - release else 1.0)
            mix[first + i] += y1 * g
            y2, y1 = y1, c1 * y1 + c2 * y2


def _add_brass(mix, start, freq, duration, amp):
    """Old valveless trumpet: a tone that settles on the lips, harmonics that brighten with loudness, slight vibrato on long notes."""
    first, n = int(start * SAMPLE_RATE), int((duration + 0.07) * SAMPLE_RATE)
    if first + n > len(mix):
        mix.extend([0.0] * (first + n - len(mix)))
    partials = [(k, math.exp(-((k * freq - 1100.0) / 1500.0) ** 2) + 0.35 / k) for k in range(1, 15) if k * freq < 9000]
    phase, seed, lip = 0.0, 777, 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.035) * (0.80 + 0.20 * math.exp(-9.0 * t) + (0.16 * t / duration if duration > 1.0 else 0.0))
        if t > duration:
            env *= math.exp(-(t - duration) * 60.0)
        bend = 1.0 - 0.028 * math.exp(-t * 55.0)
        if t > 0.40:
            bend += 0.0035 * min(1.0, (t - 0.40) * 2.0) * math.sin(2 * math.pi * 5.1 * t)
        phase += 2 * math.pi * freq * bend / SAMPLE_RATE
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        lip += 0.25 * ((seed / 0x3FFFFFFF - 1.0) - lip)
        # Harmonic k opens up with a power of the loudness that depends on k
        bright, gain, v = env ** 0.38, env, 0.0
        for k, weight in partials:
            v += weight * gain * math.sin(k * phase)
            gain *= bright
        mix[first + i] += amp * (v + lip * (0.5 * math.exp(-60.0 * t) + 0.035 * env))


def _add_hammer(mix, start, amp):
    """The thud of the felt hammer and the short, dull body sound of the wooden case."""
    first = int(start * SAMPLE_RATE)
    seed, low = 12345, 0.0
    for i in range(min(int(0.16 * SAMPLE_RATE), len(mix) - first)):
        t = i / SAMPLE_RATE
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        low += 0.16 * ((seed / 0x3FFFFFFF - 1.0) - low)
        rise = min(1.0, i / 60.0)
        mix[first + i] += amp * rise * (
            1.1 * low * math.exp(-95.0 * t)
            + 0.55 * math.sin(2 * math.pi * 118.0 * t) * math.exp(-34.0 * t)
            + 0.22 * math.sin(2 * math.pi * 287.0 * t) * math.exp(-48.0 * t)
        )


def _reverb(dry, delays, wet):
    """Echo of a small stone hall: comb filters; the tail fades softly."""
    n = len(dry) + int(0.9 * SAMPLE_RATE)
    src = dry + [0.0] * (n - len(dry))
    out = src[:]
    for d in delays:
        line = [0.0] * n
        low = 0.0
        for i in range(n):
            back = line[i - d] if i >= d else 0.0
            low += 0.45 * (back - low)
            line[i] = src[i] + 0.74 * low
        gain = wet / len(delays)
        for i in range(d, n):
            out[i] += gain * line[i - d]
    fade = int(0.8 * SAMPLE_RATE)
    for i in range(fade):
        out[n - 1 - i] *= i / fade
    return out


def write_wav_file(path, samples, channels=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(samples.tobytes())


def synthesize_chime_wav(kind, path, volume=0.5, strikes=0, style="vintage"):
    """'hour_chime' (melody + optional strikes), 'ding_dong' (one soft half-hour note) or 'tick'."""
    vol = max(0.05, min(1.0, float(volume)))

    if kind == "tick":
        n = int(SAMPLE_RATE * 0.035)
        buf = array("h", [0]) * n
        for i in range(n):
            t = i / SAMPLE_RATE
            v = math.exp(-130.0 * t) * (
                0.7 * math.sin(2 * math.pi * 680.0 * t) + 0.3 * math.sin(2 * math.pi * 1420.0 * t)
            )
            buf[i] = int(max(-32767, min(32767, 32767.0 * vol * 0.25 * v)))
        write_wav_file(path, buf)
        return

    timbre, notes = _MELODIES.get(style, _MELODIES["vintage"])
    mix = []
    peak_target = 0.82 * vol
    if kind == "ding_dong":
        _start, freq, dur, _amp = notes[0]
        if timbre == "brass":
            _add_brass(mix, 0.0, freq, 0.9, 0.8)
        else:
            _add_note(mix, 0.0, freq, dur, 0.8, timbre)
        if timbre == "rod":
            _add_hammer(mix, 0.0, 0.7)
        peak_target *= 0.6
    else:
        for start, freq, dur, amp in notes:
            if timbre == "brass":
                _add_brass(mix, start, freq, dur, amp)
            else:
                _add_note(mix, start, freq, dur, amp, timbre)
        for idx in range(max(0, min(12, int(strikes)))):
            at = FIRST_GONG + idx * GONG_STEP
            _add_note(mix, at, 196.0, 2.6, 0.9, "rod" if timbre == "rod" else "deep")
            if timbre == "rod":
                _add_hammer(mix, at, 0.8)
        if timbre in ("rod", "coil"):
            _add_hammer(mix, 0.0, 0.8)
            _add_hammer(mix, 1.0, 0.9)

    if timbre == "brass":                # a sustained sound seems louder than a bell
        peak_target *= 0.55

    left = _reverb(mix, (1687, 2053, 2411), 0.42)
    right = _reverb(mix, (1801, 2179, 2293), 0.42)
    scale = 32767.0 * peak_target / max(1e-6, max(max(map(abs, left)), max(map(abs, right))))
    out = array("h", [0]) * (2 * len(left))
    out[0::2] = array("h", [int(v * scale) for v in left])
    out[1::2] = array("h", [int(v * scale) for v in right])
    write_wav_file(path, out, channels=2)


class ChimePlayer:
    """Non-blocking background WAV player."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        from .paths import cache_dir, prune          # here, because this file also runs on its own (see _ensure_wav)
        self._cache_dir = cache_dir("audio")
        prune(self._cache_dir, (f"{_CACHE_TAG}_", "amb"), 60_000_000)
        self._player_cmd = self._detect_player()

    @staticmethod
    def _detect_player():
        return next(filter(None, map(shutil.which, ("pw-play", "paplay", "aplay"))), None)

    def prepare(self, kind, volume=0.5, strikes=0, style="vintage"):
        """Produce the WAV in the background beforehand, so there is no delay when it plays."""
        def _make():
            try:
                with self._lock:
                    self._ensure_wav(kind, volume, strikes, style)
            except Exception:
                pass
        threading.Thread(target=_make, daemon=True).start()

    def _ensure_wav(self, kind, volume, strikes, style):
        wav_path = self._cache_dir / f"{_CACHE_TAG}_{kind}_{style}_v{int(round(volume * 100))}_s{strikes}.wav"
        if not wav_path.is_file():
            tmp_path = wav_path.with_suffix(".part")
            # Synthesized in a separate process, so the scene's frame rate does not drop
            subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), kind, str(tmp_path), str(volume), str(strikes), style],
                check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            os.replace(tmp_path, wav_path)
        return wav_path

    def play_async(self, kind, volume=0.5, strikes=0, style="vintage"):
        if self._player_cmd is None:
            return
        threading.Thread(
            target=self._worker,
            args=(kind, volume, strikes, style),
            daemon=True,
        ).start()

    def _worker(self, kind, volume, strikes, style):
        try:
            with self._lock:
                wav_path = self._ensure_wav(kind, volume, strikes, style)
                if kind != "tick" and self._proc is not None and self._proc.poll() is None:
                    try:
                        self._proc.terminate()
                    except OSError:
                        pass
                proc = subprocess.Popen(
                    [self._player_cmd, str(wav_path)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if kind != "tick":
                    self._proc = proc
        except Exception:
            pass


if __name__ == "__main__":
    synthesize_chime_wav(sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4]), sys.argv[5])
