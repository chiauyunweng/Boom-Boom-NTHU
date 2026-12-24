"""大草坪彩蛋「我才是奶龍」：短短的 4 軌下落式音遊（約 23 秒）。

流程：校園大地圖大草坪上的音符 → 按 E → 對話 nailong_intro（「你有沒有聽到甚麼聲音」「我是奶龍」「我才是奶龍」）
      → 音遊 → 命中率達 PASS_ACCURACY 就過關，回到地圖時解鎖成就 real_nailong「我才是奶龍」
      失敗可以「再試一次」或「返回地圖」；遊戲中按 Esc 直接回地圖。

操作：D F J K（也可以用 ← ↓ ↑ →）對應四條軌道，音符碰到判定線時按下。
判定：Perfect ±PERFECT_MS、Good ±GOOD_MS，音符過了判定線 GOOD_MS 還沒按就是 Miss；沒有音符時亂按不扣分。

音樂和譜面來自同一份 SONG（每小節 8 個八分音符）：旋律的每個音就是一顆音符，音高決定軌道。
音檔 assets/bgm/nailong_rhythm.wav 由 tools/make_nailong_rhythm.py 用 render_song() 產生；
找不到音檔時會在遊戲裡現場合成（比較慢，會先顯示「載入中」）。

用法：
    from scenes.rhythm_game import play_nailong_event
    play_nailong_event()      # 對話＋音遊（含重試）；過關回傳 True 並解鎖成就
"""
import array
import io
import math
import random
import sys
import wave
from pathlib import Path

import pygame

import achievements
from scenes import music, sfx
from scenes.dialogue_scene import (
    FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present, get_virtual_screen, handle_window_event,
    play_dialogue, screen_to_virtual,
)

SONG_PATH = Path(__file__).resolve().parent.parent / "assets" / "bgm" / "nailong_rhythm.wav"
ACHIEVEMENT_ID = "real_nailong"
DIALOGUE = "nailong_intro"

# ---------------- 曲子與譜面 ----------------
BPM = 128
BEAT = 60 / BPM
EIGHTH = BEAT / 2
RATE = 22050                 # 合成取樣率（單聲道）
NOTE_HZ = {
    "C3": 130.81, "F2": 87.31, "G2": 98.00, "A2": 110.00,
    "C4": 261.63, "D4": 293.66, "E4": 329.63, "G4": 392.00, "A4": 440.00,
    "C5": 523.25, "D5": 587.33, "E5": 659.25,
}
LANE_OF = {"C4": 0, "D4": 0, "E4": 1, "G4": 1, "A4": 2, "C5": 2, "D5": 3, "E5": 3}   # 音越高越右邊
# 每小節 8 格八分音符；"-" 是休止或延長。前兩小節只有鼓和貝斯（預備拍），最後一小節收尾
SONG = [
    "- - - - - - - -", "- - - - - - - -",
    "C5 - A4 - G4 - E4 -", "G4 - A4 - C5 - - -",
    "E5 - D5 - C5 - A4 -", "G4 - E4 - G4 - - -",
    "C5 C5 A4 - G4 G4 E4 -", "D4 - E4 - G4 - A4 -",
    "C5 - E5 - D5 C5 A4 -", "G4 - A4 - C5 - - -",
    "E5 D5 C5 A4 G4 A4 C5 -", "C5 - - - C4 - - -",
]
BASS = ["C3", "A2", "F2", "G2"]      # 每小節的貝斯根音（四小節一輪）
TAIL_SEC = 1.2                       # 最後一小節後再留一點時間


def chart():
    """[(秒數, 軌道, 音名), ...]，依時間排序。"""
    out = []
    for bar, line in enumerate(SONG):
        for k, tok in enumerate(line.split()):
            if tok != "-":
                out.append((bar * 8 * EIGHTH + k * EIGHTH, LANE_OF[tok], tok))
    return out


def song_length():
    return len(SONG) * 8 * EIGHTH + TAIL_SEC


def render_song(rate=RATE):
    """合成整首曲子（16-bit 單聲道 array）。旋律用方波、貝斯用三角波、鼓用雜訊與下滑的正弦波。"""
    n = int(song_length() * rate)
    mix = [0.0] * n
    rng = random.Random(7)

    def add(start, dur, fn, vol):
        i0 = int(start * rate)
        m = min(int(dur * rate), n - i0)
        for i in range(m):
            t = i / rate
            env = min(1.0, i / 40) * max(0.0, 1 - i / m) ** 1.5
            mix[i0 + i] += vol * env * fn(t)

    def square(freq, duty=0.25):
        return lambda t: 1.0 if (t * freq) % 1.0 < duty else -1.0

    def tri(freq):
        return lambda t: 4 * abs((t * freq) % 1.0 - 0.5) - 1

    def kick(t):
        return math.sin(2 * math.pi * (120 * t - 350 * t * t))

    def noise(t):
        return rng.uniform(-1, 1)

    for bar, line in enumerate(SONG):
        t0 = bar * 8 * EIGHTH
        for b in range(4):                                     # 鼓：大鼓 1、3 拍，小鼓 2、4 拍，每個八分音符一下鈸
            tb = t0 + b * BEAT
            if b % 2 == 0:
                add(tb, 0.12, kick, 0.55)
            else:
                add(tb, 0.10, noise, 0.25)
            add(tb + EIGHTH, 0.03, noise, 0.10)
            add(tb, 0.03, noise, 0.07)
            root = NOTE_HZ[BASS[bar % 4]]                       # 貝斯：根音、八度交替
            add(tb, BEAT * 0.9, tri(root * (2 if b % 2 else 1)), 0.30)
        toks = line.split()
        for k, tok in enumerate(toks):                          # 旋律：音長延續到下一個音之前
            if tok == "-":
                continue
            length = 1
            while k + length < len(toks) and toks[k + length] == "-":
                length += 1
            add(t0 + k * EIGHTH, min(length, 3) * EIGHTH * 0.95, square(NOTE_HZ[tok]), 0.22)
            add(t0 + k * EIGHTH, 0.06, square(NOTE_HZ[tok] * 2, 0.5), 0.08)   # 咚的一下起音
    peak = max(1e-6, max(abs(v) for v in mix))
    scale = 32767 * 0.9 / peak
    return array.array("h", (int(v * scale) for v in mix))


def song_wav_bytes(rate=RATE):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(render_song(rate).tobytes())
    return buf.getvalue()


_sound_cache = {}


def _song_sound():
    if not pygame.mixer.get_init():
        return None
    if "song" not in _sound_cache:
        try:
            if SONG_PATH.exists():
                _sound_cache["song"] = pygame.mixer.Sound(str(SONG_PATH))
            else:
                print(f"[rhythm_game] 找不到 {SONG_PATH}，改為現場合成")
                _sound_cache["song"] = pygame.mixer.Sound(file=io.BytesIO(song_wav_bytes()))
        except pygame.error as e:
            print(f"[rhythm_game] 載入音樂失敗：{e}")
            _sound_cache["song"] = None
    return _sound_cache["song"]


# ---------------- 遊戲設定 ----------------
LANES = 4
LANE_W = 170
LANE_X0 = SCREEN_W // 2 - LANES * LANE_W // 2
JUDGE_Y = 860
TOP_Y = 150
SPEED = 640                  # 音符下落速度（px/秒）
PERFECT_MS = 60
GOOD_MS = 130
AUDIO_LATENCY = 0.04         # 音效輸出延遲補償（秒）
PASS_ACCURACY = 0.6          # 命中率（Perfect 算 1、Good 算 0.6）達到這個就過關
SCORE_PERFECT, SCORE_GOOD = 100, 60
KEYS = {pygame.K_d: 0, pygame.K_f: 1, pygame.K_j: 2, pygame.K_k: 3,
        pygame.K_LEFT: 0, pygame.K_DOWN: 1, pygame.K_UP: 2, pygame.K_RIGHT: 3}
KEY_LABELS = ["D", "F", "J", "K"]
LANE_COLORS = [(255, 214, 90), (255, 170, 70), (120, 210, 255), (170, 140, 255)]
JUDGE_COLORS = {"PERFECT": (255, 225, 90), "GOOD": (120, 220, 255), "MISS": (255, 90, 90)}
TITLE = "我才是奶龍"
BG_TOP, BG_BOTTOM = (40, 26, 70), (120, 80, 30)

BTN_RETRY = pygame.Rect(0, 0, 300, 80)
BTN_LEAVE = pygame.Rect(0, 0, 300, 80)
BTN_RETRY.center = (SCREEN_W // 2 - 180, 790)
BTN_LEAVE.center = (SCREEN_W // 2 + 180, 790)
BTN_OK = pygame.Rect(0, 0, 340, 80)
BTN_OK.center = (SCREEN_W // 2, 790)


def _quit():
    pygame.quit()
    sys.exit()


def _gradient():
    if "bg" not in _sound_cache:
        bg = pygame.Surface((SCREEN_W, SCREEN_H))
        for y in range(SCREEN_H):
            k = y / SCREEN_H
            bg.fill([int(a + (b - a) * k) for a, b in zip(BG_TOP, BG_BOTTOM)], (0, y, SCREEN_W, 1))
        _sound_cache["bg"] = bg
    return _sound_cache["bg"]


def _panel(target, rect, fill, border, width=3, radius=16):
    s = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(s, fill, s.get_rect(), border_radius=radius)
    pygame.draw.rect(s, border, s.get_rect(), width, border_radius=radius)
    target.blit(s, rect)


class _Round:
    """一次遊玩的狀態。"""

    def __init__(self):
        self.notes = [{"t": t, "lane": lane, "hit": None} for t, lane, _ in chart()]
        self.score = self.combo = self.max_combo = 0
        self.counts = {"PERFECT": 0, "GOOD": 0, "MISS": 0}
        self.popup = None                     # (文字, 剩餘 ms)
        self.flash = [0] * LANES              # 每條軌道按下的閃光
        self.sparks = []                      # [軌道, 剩餘 ms]

    def judge(self, name, note=None):
        self.counts[name] += 1
        if note is not None:
            note["hit"] = name
        if name == "MISS":
            self.combo = 0
        else:
            self.combo += 1
            self.max_combo = max(self.max_combo, self.combo)
            self.score += SCORE_PERFECT if name == "PERFECT" else SCORE_GOOD
        self.popup = (name, 450)

    def press(self, lane, now):
        self.flash[lane] = 120
        cands = [n for n in self.notes if n["hit"] is None and n["lane"] == lane
                 and abs(n["t"] - now) * 1000 <= GOOD_MS]
        if not cands:
            return                             # 沒有音符可打：不扣分
        n = min(cands, key=lambda n: abs(n["t"] - now))
        self.judge("PERFECT" if abs(n["t"] - now) * 1000 <= PERFECT_MS else "GOOD", n)
        self.sparks.append([lane, 260])

    def update(self, now, dt):
        for n in self.notes:
            if n["hit"] is None and (now - n["t"]) * 1000 > GOOD_MS:
                self.judge("MISS", n)
        self.flash = [max(0, f - dt) for f in self.flash]
        self.sparks = [[l, ms - dt] for l, ms in self.sparks if ms > dt]
        if self.popup:
            self.popup = (self.popup[0], self.popup[1] - dt) if self.popup[1] > dt else None

    def accuracy(self):
        total = len(self.notes)
        return (self.counts["PERFECT"] + 0.6 * self.counts["GOOD"]) / total if total else 0.0

    def passed(self):
        return self.accuracy() >= PASS_ACCURACY


def _lane_rect(lane):
    return pygame.Rect(LANE_X0 + lane * LANE_W, TOP_Y, LANE_W, JUDGE_Y + 70 - TOP_Y)


def _draw_field(target, rd, now, fonts, started):
    target.blit(_gradient(), (0, 0))
    title = fonts[64].render(TITLE, FONT_ANTIALIAS, (255, 230, 120))
    target.blit(title, title.get_rect(midtop=(SCREEN_W // 2, 28)))
    field = pygame.Surface((LANES * LANE_W, JUDGE_Y + 70 - TOP_Y), pygame.SRCALPHA)
    field.fill((10, 8, 25, 170))
    target.blit(field, (LANE_X0, TOP_Y))
    for lane in range(LANES):
        r = _lane_rect(lane)
        if rd.flash[lane]:
            glow = pygame.Surface(r.size, pygame.SRCALPHA)
            glow.fill((*LANE_COLORS[lane], int(90 * rd.flash[lane] / 120)))
            target.blit(glow, r)
        if lane:
            pygame.draw.line(target, (90, 80, 130), r.topleft, r.bottomleft, 2)
        key = fonts[48].render(KEY_LABELS[lane], FONT_ANTIALIAS, LANE_COLORS[lane])
        kr = key.get_rect(center=(r.centerx, JUDGE_Y + 110))
        _panel(target, kr.inflate(44, 16), (0, 0, 0, 160), LANE_COLORS[lane], 3, 12)
        target.blit(key, kr)
    pygame.draw.rect(target, (140, 120, 200), (LANE_X0, TOP_Y, LANES * LANE_W, JUDGE_Y + 70 - TOP_Y), 3)
    pygame.draw.line(target, (255, 255, 255), (LANE_X0, JUDGE_Y), (LANE_X0 + LANES * LANE_W, JUDGE_Y), 5)
    # 音符
    for n in rd.notes:
        if n["hit"] is not None:
            continue
        y = JUDGE_Y - (n["t"] - now) * SPEED
        if y < TOP_Y - 30 or y > JUDGE_Y + 80:
            continue
        r = pygame.Rect(0, 0, LANE_W - 30, 36)
        r.center = (_lane_rect(n["lane"]).centerx, int(y))
        pygame.draw.rect(target, (40, 25, 10), r.move(0, 4), border_radius=12)
        pygame.draw.rect(target, LANE_COLORS[n["lane"]], r, border_radius=12)
        pygame.draw.rect(target, (255, 255, 255), r.inflate(-20, -24), border_radius=4)
    for lane, ms in rd.sparks:                                 # 打中的光圈
        k = 1 - ms / 260
        c = _lane_rect(lane).centerx
        pygame.draw.circle(target, LANE_COLORS[lane], (c, JUDGE_Y), int(30 + 50 * k), max(1, int(8 * (1 - k))))
    # 判定文字、連擊、分數、進度
    if rd.popup:
        name, ms = rd.popup
        s = fonts[64].render(name, FONT_ANTIALIAS, JUDGE_COLORS[name])
        s.set_alpha(int(255 * min(1, ms / 200)))
        target.blit(s, s.get_rect(center=(SCREEN_W // 2, JUDGE_Y - 230 - (450 - ms) * 0.08)))
    if rd.combo >= 2:
        s = fonts[48].render(f"{rd.combo} COMBO", FONT_ANTIALIAS, (255, 255, 255))
        target.blit(s, s.get_rect(center=(SCREEN_W // 2, JUDGE_Y - 320)))
    side_x = LANE_X0 + LANES * LANE_W + 60
    for k, (label, val) in enumerate((("SCORE", rd.score), ("COMBO", rd.combo),
                                      ("PERFECT", rd.counts["PERFECT"]), ("GOOD", rd.counts["GOOD"]),
                                      ("MISS", rd.counts["MISS"]))):
        s = fonts[32].render(f"{label}  {val}", FONT_ANTIALIAS,
                             JUDGE_COLORS.get(label, (255, 255, 255)))
        target.blit(s, (side_x, TOP_Y + 20 + k * 56))
    prog = max(0.0, min(1.0, now / song_length())) if started else 0.0
    bar = pygame.Rect(LANE_X0, TOP_Y - 26, LANES * LANE_W, 12)
    pygame.draw.rect(target, (60, 50, 90), bar, border_radius=6)
    pygame.draw.rect(target, (255, 214, 90), (bar.x, bar.y, int(bar.w * prog), bar.h), border_radius=6)
    help_lines = ["音符碰到白線時按下", "D F J K（或 ← ↓ ↑ →）", "Esc 回到地圖"]
    for k, line in enumerate(help_lines):
        s = fonts[32].render(line, FONT_ANTIALIAS, (230, 220, 255))
        target.blit(s, s.get_rect(topright=(LANE_X0 - 60, TOP_Y + 20 + k * 56)))


def _button(target, rect, text, font, hover):
    _panel(target, rect, (255, 214, 90, 250) if hover else (40, 30, 70, 240), (255, 240, 180), 4, 16)
    s = font.render(text, FONT_ANTIALIAS, (40, 25, 10) if hover else (255, 255, 255))
    target.blit(s, s.get_rect(center=rect.center))


def _draw_result(target, rd, fonts, mouse):
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 170))
    target.blit(shade, (0, 0))
    box = pygame.Rect(0, 0, 900, 620)
    box.center = (SCREEN_W // 2, SCREEN_H // 2)
    _panel(target, box, (25, 18, 45, 245), (255, 214, 90), 4, 24)
    ok = rd.passed()
    head = fonts[64].render("過關！你才是奶龍！" if ok else "差一點……冒牌貨贏了", FONT_ANTIALIAS,
                            (255, 225, 90) if ok else (255, 120, 120))
    target.blit(head, head.get_rect(midtop=(box.centerx, box.y + 40)))
    lines = [f"分數 {rd.score}", f"命中率 {rd.accuracy() * 100:.0f}%（過關要 {PASS_ACCURACY * 100:.0f}%）",
             f"PERFECT {rd.counts['PERFECT']}　GOOD {rd.counts['GOOD']}　MISS {rd.counts['MISS']}",
             f"最大連擊 {rd.max_combo}"]
    for k, line in enumerate(lines):
        s = fonts[32].render(line, FONT_ANTIALIAS, (255, 255, 255))
        target.blit(s, s.get_rect(midtop=(box.centerx, box.y + 150 + k * 56)))
    if ok:
        _button(target, BTN_OK, "回到地圖 (Enter)", fonts[32], BTN_OK.collidepoint(mouse))
    else:
        _button(target, BTN_RETRY, "再試一次 (R)", fonts[32], BTN_RETRY.collidepoint(mouse))
        _button(target, BTN_LEAVE, "返回地圖 (Esc)", fonts[32], BTN_LEAVE.collidepoint(mouse))


def run_rhythm():
    """玩音遊（含失敗後重試）。過關回傳 True；中途 Esc 或失敗後選「返回地圖」回傳 False。"""
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    fonts = {n: _make_font(n) for n in (32, 48, 64)}
    pygame.key.stop_text_input()                 # 避免中文輸入法吃掉 D F J K
    target = canvas
    target.blit(_gradient(), (0, 0))
    s = fonts[48].render("載入中……", FONT_ANTIALIAS, (255, 255, 255))
    target.blit(s, s.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2)))
    _present(pygame.display.get_surface(), canvas)
    pygame.display.flip()
    song = _song_sound()
    music.stop(300)
    mouse = (0, 0)
    try:
        while True:
            result = _play_round(canvas, clock, fonts, song)
            if result is None:
                return False                            # Esc：直接回地圖
            rd = result
            pygame.event.clear()
            while True:                                 # 結算畫面
                clock.tick(60)
                choice = None
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        _quit()
                    if handle_window_event(event):
                        continue
                    if event.type == pygame.MOUSEMOTION:
                        mouse = screen_to_virtual(event.pos, clamp=True)
                    elif event.type == pygame.KEYDOWN:
                        if rd.passed() and event.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE):
                            choice = "ok"
                        elif not rd.passed() and event.key in (pygame.K_r, pygame.K_RETURN, pygame.K_SPACE):
                            choice = "retry"
                        elif not rd.passed() and event.key == pygame.K_ESCAPE:
                            choice = "leave"
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        pos = screen_to_virtual(event.pos)
                        if pos is None:
                            continue
                        if rd.passed() and BTN_OK.collidepoint(pos):
                            choice = "ok"
                        elif not rd.passed() and BTN_RETRY.collidepoint(pos):
                            choice = "retry"
                        elif not rd.passed() and BTN_LEAVE.collidepoint(pos):
                            choice = "leave"
                if choice:
                    sfx.play("cancel" if choice == "leave" else "success" if choice == "ok" else "pickup")
                    break
                _draw_field(canvas, rd, song_length(), fonts, True)
                _draw_result(canvas, rd, fonts, mouse)
                _present(pygame.display.get_surface(), canvas)
                pygame.display.flip()
            if choice == "ok":
                return True
            if choice == "leave":
                return False
    finally:
        if song is not None:
            song.stop()


def _play_round(canvas, clock, fonts, song):
    """玩一次。打完回傳 _Round；按 Esc 回傳 None。"""
    rd = _Round()
    pygame.event.clear()
    # 開始前：等玩家按空白鍵
    while True:
        clock.tick(60)
        go = False
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            if handle_window_event(event):
                continue
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return None
                if event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    go = True
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and screen_to_virtual(event.pos):
                go = True
        if go:
            break
        _draw_field(canvas, rd, -2.0, fonts, False)
        tip = fonts[48].render("按空白鍵開始（前兩小節是預備拍）", FONT_ANTIALIAS, (255, 255, 255))
        tr = tip.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2 - 60))
        _panel(canvas, tr.inflate(60, 30), (0, 0, 0, 200), (255, 214, 90), 3, 14)
        canvas.blit(tip, tr)
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()

    if song is not None:
        song.set_volume(min(1.0, music._volume * 5))       # 背景音樂預設 0.1 很小聲，音遊要聽得到節奏
        song.play()
    start = pygame.time.get_ticks()
    clock.tick()
    while True:
        dt = clock.tick(60)
        now = (pygame.time.get_ticks() - start) / 1000 - AUDIO_LATENCY
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            if handle_window_event(event):
                continue
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if song is not None:
                        song.stop()
                    return None
                lane = KEYS.get(event.key)
                if lane is not None:
                    rd.press(lane, now)
        rd.update(now, dt)
        if now >= song_length():
            return rd
        _draw_field(canvas, rd, now, fonts, True)
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


def play_nailong_event():
    """大草坪彩蛋：對話 → 音遊。過關解鎖「我才是奶龍」並回傳 True。"""
    play_dialogue(DIALOGUE)
    won = run_rhythm()
    pygame.event.clear()
    if won:
        achievements.unlock(ACHIEVEMENT_ID)
    return won


if __name__ == "__main__":
    from scenes.dialogue_scene import init_display
    init_display("我才是奶龍")
    print("過關" if play_nailong_event() else "沒過")
    pygame.quit()
