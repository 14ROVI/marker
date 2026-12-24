"""Synthesise the soundtrack from the video's own cue sheet.

Everything is generated here, so there is nothing to license. Keystrokes, marker
strokes and hits land on the times in cues.json; the band plays around them at
120 bpm, stops just before the font swap, and comes back in on it.
"""

import json
import sys
import wave

import numpy as np

SR = 48000
BEAT = 0.5
DROP = 18.0  # the font swap
BREAK = 17.5  # the band stops here
OUTRO = 26.0

cues = json.load(open(sys.argv[1]))
N = int((cues["duration"] + 0.5) * SR)
rng = np.random.default_rng(7)
buses = {name: np.zeros((N, 2)) for name in ("drums", "tonal", "fx")}


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def t_axis(seconds):
    return np.arange(int(seconds * SR)) / SR


def band(x, low, high):
    """Zero-phase band-pass with soft edges."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    gain = 1 / (1 + (low / np.maximum(f, 1e-3)) ** 4) / (1 + (f / high) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


def put(bus, at, x, gain=1.0, pan=0.0):
    i = int(round(at * SR))
    x = x[: max(0, N - i)]
    left, right = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    buses[bus][i : i + len(x)] += np.outer(x * gain, [left, right]) * 1.414


# --- instruments -----------------------------------------------------------


def kick():
    t = t_axis(0.32)
    phase = 2 * np.pi * np.cumsum(48 + 130 * np.exp(-t * 38)) / SR
    return np.sin(phase) * np.exp(-t * 11) + 0.25 * rng.normal(size=len(t)) * np.exp(-t * 400)


def clap():
    t = t_axis(0.25)
    env = sum(np.exp(-np.maximum(t - d, 0) * 90) * (t >= d) for d in (0, 0.011, 0.022)) + 0.7 * np.exp(-t * 22)
    return band(rng.normal(size=len(t)), 900, 5200) * env


def hat(decay=70):
    t = t_axis(0.12)
    return band(rng.normal(size=len(t)), 7500, 15000) * np.exp(-t * decay)


def pluck(note, length=0.9):  # marimba-like
    t, f = t_axis(length), hz(note)
    return (np.sin(2 * np.pi * f * t) * np.exp(-t * 6) + 0.35 * np.sin(2 * np.pi * f * 4 * t) * np.exp(-t * 22)
            + 0.12 * np.sin(2 * np.pi * f * 9.2 * t) * np.exp(-t * 45)) * np.minimum(t / 0.002, 1)  # fmt: skip


def bass(note, length):
    t, f = t_axis(length), hz(note)
    x = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(6 * np.pi * f * t)
    return np.tanh(1.4 * x) * np.minimum(t / 0.004, 1) * np.minimum((length - t) / 0.03, 1) * np.exp(-t * 1.8)


def pad(notes, length):
    t = t_axis(length)
    x = sum(np.sin(2 * np.pi * hz(n) * d * t + p) for n in notes for d, p in ((0.997, 0), (1.003, 2), (2.0, 1)))
    return x / len(notes) * np.minimum(t / 0.25, 1) * np.minimum((length - t) / 0.35, 1)


def key_click(char):
    t = t_axis(0.05)
    body = {" ": 420, "\n": 330}.get(char, rng.uniform(900, 1500))
    x = band(rng.normal(size=len(t)), 1800, 7000) * np.exp(-t * 190)
    return x + 0.5 * np.sin(2 * np.pi * body * t) * np.exp(-t * 150)


def swish(length, rising=True):  # felt tip on paper
    t = t_axis(length)
    p = t / length
    noise = rng.normal(size=len(t))
    low, high = band(noise, 500, 1800), band(noise, 2500, 9000)
    mix = p if rising else 1 - p
    grain = 0.75 + 0.25 * np.sin(2 * np.pi * 9 * t / length)
    return (low * (1 - mix) + high * mix) * np.sin(np.pi * p**0.8) * grain


def pop():
    t = t_axis(0.12)
    return np.sin(2 * np.pi * np.cumsum(320 + 500 * np.minimum(t / 0.05, 1)) / SR) * np.exp(-t * 32)


# --- the band --------------------------------------------------------------

# Two-second bars: Dmaj9, Bm9, Gmaj9, A6
CHORDS = [
    (38, [62, 66, 69, 73, 76]),
    (35, [59, 62, 66, 69, 73]),
    (31, [59, 62, 66, 67, 69]),
    (33, [61, 64, 66, 69, 71]),
]
RIFF = [(0, 4), (0.75, 2), (1.5, 3), (2, 1), (2.75, 4), (3.25, 2), (3.5, 3)]  # beat, chord tone
BASS = [(0, 0, 0.7), (0.75, 0, 0.35), (1.5, 12, 0.4), (2.5, 0, 0.7), (3.5, 7, 0.4)]

kicks = []
for bar in range(int(cues["duration"] / 2)):
    start = bar * 2.0
    root, chord = CHORDS[bar % 4] if start < DROP else CHORDS[(bar - 9) % 4]
    if start >= OUTRO:
        root, chord = CHORDS[0]
    if start >= OUTRO + 2:
        continue
    playing = lambda at: at < BREAK - 0.01 or at >= DROP - 0.01
    intro, outro = start < 4, start >= OUTRO
    length = 2.0 if start != 16 else BREAK - 16
    put("tonal", start, pad(chord[:4], 3.6 if outro else length + 0.3 * (start != 16)), 0.06 if intro else 0.09)
    for beat, tone in RIFF:
        at = start + beat * BEAT
        if playing(at) and not (intro and start == 0 and beat % 1):
            put("tonal", at, pluck(chord[tone] + 12), 0.3 if not intro else 0.22, pan=0.5 * np.sin(beat * 2.1))
    if outro:
        put("tonal", start, bass(root, 1.8), 0.32)
        put("drums", start, kick(), 0.8)
        kicks.append(start)
        continue
    if intro and start == 0:
        continue
    for beat, step, dur in BASS:
        at = start + beat * BEAT
        if playing(at):
            put("tonal", at, bass(root + step, dur * BEAT), 0.2)
    for beat in range(4):
        at = start + beat * BEAT
        if not playing(at):
            continue
        put("drums", at, kick(), 0.6)
        kicks.append(at)
        if beat % 2 and not intro:
            put("drums", at, clap(), 0.3)
        if not intro:
            for off, gain in ((0, 0.05), (0.13, 0.03), (0.25, 0.1), (0.38, 0.04)):  # slight swing
                put("drums", at + off, hat(28 if off == 0.25 else 80), gain * (1.3 if start >= DROP else 1), pan=0.25)

# Riser into the silence, impact on the swap, final chord.
t = t_axis(BREAK - 16)
rise = band(rng.normal(size=len(t)), 1500, 9000) * (t / t[-1]) ** 2.5
put("fx", 16, rise, 0.16)
t = t_axis(1.6)
put("fx", DROP, np.sin(2 * np.pi * np.cumsum(38 + 60 * np.exp(-t * 9)) / SR) * np.exp(-t * 3), 0.6)
put("fx", DROP, band(rng.normal(size=len(t)), 3000, 12000) * np.exp(-t * 3.5), 0.13)
for i, n in enumerate([62, 69, 73, 76, 81]):
    put("tonal", OUTRO + 2.5 + i * 0.035, pluck(n, 1.8), 0.2, pan=(i - 2) * 0.3)
put("tonal", OUTRO + 2.5, bass(38, 1.2), 0.3)

# --- sound effects from the cue sheet ---------------------------------------

previous = -1
for at, char in cues["keys"]:
    if at - previous > 0.028:  # fast runs would blur into noise
        put("fx", at, key_click(char), rng.uniform(0.18, 0.27), pan=rng.uniform(-0.25, 0.25))
        previous = at
for at, _ in cues["cuts"]:
    put("fx", at, pop(), 0.25)
for at in cues["pops"]:
    put("fx", at, pop(), 0.28)
for at in cues["wipes"]:
    put("fx", at - 0.55, swish(0.6), 0.34)
for at, power in cues["hits"]:
    put("fx", at, swish(0.3, rising=False), 0.2 * power)
    chord = CHORDS[int(at // 2) % 4][1] if at < DROP else CHORDS[0][1]
    for i, tone in enumerate((2, 4) if power < 1 else (1, 2, 4)):
        put("tonal", at + i * 0.045, pluck(chord[tone] + 24, 1.1), 0.2 * power, pan=0.3 * i - 0.3)

# --- mix ---------------------------------------------------------------------

duck = np.ones(N)
for at in kicks:
    i = int(at * SR)
    n = min(int(0.28 * SR), N - i)
    duck[i : i + n] = np.minimum(duck[i : i + n], 1 - 0.45 * np.exp(-np.arange(n) / SR * 12))
buses["tonal"] *= duck[:, None]

t = t_axis(1.1)
size = 2 ** int(np.ceil(np.log2(N + len(t))))
for name, wet in (("tonal", 0.16), ("fx", 0.07), ("drums", 0.03)):  # small room
    for ch in range(2):
        room = band(rng.normal(size=len(t)), 250, 6000) * np.exp(-t * 6)
        room /= np.sqrt(np.sum(room**2))
        dry = buses[name][:, ch]
        echo = np.fft.irfft(np.fft.rfft(dry, size) * np.fft.rfft(room, size), size)[:N]
        dry += wet * echo

# Nothing but a breath of room tone in the gap before the swap.
gap = np.ones(N)
a, b = int((BREAK + 0.06) * SR), int(DROP * SR)
gap[a:b] = 0.12
gap[a - 1200 : a] = np.linspace(1, 0.12, 1200)
mix = (buses["drums"] + buses["tonal"]) * gap[:, None] + buses["fx"]
mix = np.tanh(mix * 1.5)
end = int(cues["duration"] * SR)
mix = mix[:end]
mix[-int(0.5 * SR) :] *= np.linspace(1, 0, int(0.5 * SR))[:, None] ** 1.5
mix *= 0.89 / np.abs(mix).max()

with wave.open(sys.argv[2], "wb") as f:
    f.setnchannels(2)
    f.setsampwidth(2)
    f.setframerate(SR)
    f.writeframes((mix * 32767).astype("<i2").tobytes())
