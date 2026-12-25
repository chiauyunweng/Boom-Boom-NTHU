"""從本機的 assets/bgm/nailong_rhythm.mp3 自動產生音遊譜面 assets/bgm/nailong_rhythm_beatmap.json。

mp3 只放在自己電腦（已列在 .gitignore，不會進 git）；沒有 mp3 時遊戲會改用 tools/make_nailong_rhythm.py
合成的原創配樂和 scenes/rhythm_game.py 裡的 SONG 譜面。

做法：
  1. 用 pygame 解碼 mp3，算出每 256 個取樣一格的頻譜通量（onset 強度）。
  2. 在 BPM_RANGE 裡找最符合重音的 BPM 與第一拍位置（梳狀濾波）。
  3. 把節拍切成八分音符格點：正拍（四分音符）重音夠強就出音符，反拍要更強才出，避免太密。
  4. 每顆音符依那一瞬間的主要音高分到 4 軌（音越高越右邊），並避免同一軌連打太多次。

用法（需要 numpy，只有產生譜面時才需要）：
    uv run --with numpy python tools/make_nailong_beatmap.py
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import os  # noqa: E402

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from scenes.rhythm_game import MP3_PATH, BEATMAP_PATH  # noqa: E402

RATE = 22050
HOP, WIN = 256, 1024
BPM_RANGE = (110, 150)
FIRST_NOTE_SEC = 1.6         # 音符從天上掉到判定線要 1.1 秒，太早的不出
LAST_NOTE_MARGIN = 0.8       # 淡出前就收尾
ON_BEAT_PCT = 25             # 正拍：比所有正拍中第幾百分位還強才出音符
OFF_BEAT_PCT = 80            # 反拍：要比所有反拍中第幾百分位還強才出（反拍音符比較少）
SNAP_SEC = 0.035             # 在格點前後這麼近的範圍找重音
MAX_SAME_LANE = 2            # 同一軌最多連續幾顆


def decode(path):
    pygame.mixer.init(frequency=RATE, size=-16, channels=1)
    snd = pygame.mixer.Sound(str(path))
    x = np.frombuffer(snd.get_raw(), dtype=np.int16).astype(float) / 32768
    return x, snd.get_length()


def analyse(x):
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP] * np.hanning(WIN)
    spec = np.abs(np.fft.rfft(frames, axis=1))
    logs = np.log1p(100 * spec)
    flux = np.concatenate([[0], np.maximum(0, np.diff(logs, axis=0)).sum(1)])
    flux = np.maximum(0, flux - np.convolve(flux, np.ones(16) / 16, "same"))
    freqs = np.fft.rfftfreq(WIN, 1 / RATE)
    band = (freqs > 180) & (freqs < 2000)
    pitch = freqs[band][np.argmax(spec[:, band], axis=1)]
    return flux, pitch, RATE / HOP


def find_tempo(flux, fps):
    best = (0, 0, 0)
    for bpm in np.arange(BPM_RANGE[0], BPM_RANGE[1], 0.02):
        per = 60 / bpm * fps
        n = int(len(flux) / per) - 1
        for ph in np.arange(0, per, 0.25):
            score = flux[(ph + per * np.arange(n)).astype(int)].mean()
            if score > best[0]:
                best = (score, bpm, ph / fps)
    return best[1], best[2]


def build(flux, pitch, fps, bpm, phase, length):
    beat = 60 / bpm
    first = phase - beat * int(phase / beat)
    slots = []                                   # (秒, 是否正拍, 強度, 音高)
    k = 0
    while True:
        t = first + k * beat / 2
        on_beat = k % 2 == 0
        k += 1
        if t > length - LAST_NOTE_MARGIN:
            break
        if t < FIRST_NOTE_SEC:
            continue
        lo, hi = int((t - SNAP_SEC) * fps), int((t + SNAP_SEC) * fps) + 1
        i = lo + int(np.argmax(flux[lo:hi]))
        slots.append((t, on_beat, flux[i], pitch[i]))
    on_th = np.percentile([s[2] for s in slots if s[1]], ON_BEAT_PCT)
    off_th = np.percentile([s[2] for s in slots if not s[1]], OFF_BEAT_PCT)
    notes = [[round(float(t), 4), float(p)] for t, on, st, p in slots if st >= (on_th if on else off_th)]
    # 依音高分軌：用全曲音高的四分位數切
    qs = np.percentile([p for _, p in notes], [25, 50, 75])
    out, run_lane, run = [], None, 0
    for t, p in notes:
        lane = int(np.searchsorted(qs, p))
        if lane == run_lane:
            run += 1
            if run > MAX_SAME_LANE:
                lane = (lane + (1 if lane < 2 else -1)) % 4
                run = 1
        else:
            run = 1
        run_lane = lane
        out.append([t, lane])
    return out


def main():
    if not MP3_PATH.exists():
        sys.exit(f"找不到 {MP3_PATH}")
    x, length = decode(MP3_PATH)
    flux, pitch, fps = analyse(x)
    bpm, phase = find_tempo(flux, fps)
    notes = build(flux, pitch, fps, bpm, phase, length)
    data = {"source": MP3_PATH.name, "bpm": round(float(bpm), 2), "first_beat": round(float(phase), 4),
            "length": round(float(length), 3), "notes": notes}
    BEATMAP_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    lanes = [sum(1 for _, l in notes if l == i) for i in range(4)]
    print(f"BPM {bpm:.2f}，第一拍 {phase:.3f} 秒，長度 {length:.2f} 秒，{len(notes)} 顆音符（各軌 {lanes}）")
    print(f"已寫入 {BEATMAP_PATH}")


if __name__ == "__main__":
    main()
