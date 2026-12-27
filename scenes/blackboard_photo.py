"""綜四彩蛋「黑板前自拍」：一分鐘內幫他喬好手機角度，把黑板上的每組字都拍下來。

流程：校園大地圖走到綜四門口 → 按 E → 對話 selfie_intro（微積分課要跟黑板合照點名）→ 說明卡 →（開始）遊戲 → 三組字都拍到 → 「繼續」→ 上傳點名照片的畫面 → 「繼續」回地圖，解鎖成就 big_curve「大調分」
      → 對話 selfie_end；時間到先播對話 selfie_fail，再選「再試一次」或「返回地圖」；遊戲中按 Esc 直接回地圖。

操作：拖曳手機畫面（或方向鍵／WASD）移動手機，Q／E 或滑鼠滾輪轉動，也可以拖下方水平儀的圓點；
      空白鍵／Enter 或「拍照」按鈕拍照。
每一張要：字在畫面裡、完整、沒被他擋住、手機是正的（圓點在中間的框裡），他的臉也要在畫面裡。

移植自 blackboard_photo.html；素材 assets/bg/bg_game_blackboard.png（教室，520x214 像素畫）、
assets/char/char_short_and_square_idle.png（矮為方，和對話用同一張）。以下大小都用「像素畫的一格」當單位，畫的時候放大 Z 倍。

用法：
    from scenes.blackboard_photo import play_blackboard_photo
    play_blackboard_photo()     # 過關回傳 True 並解鎖成就
"""
import math
import random
import sys
from pathlib import Path

import pygame

import achievements
from scenes import settings, sfx
from scenes.dialogue_scene import (
    SCREEN_H, SCREEN_W, _find_font, _make_font, _present, _wrap, get_virtual_screen, handle_window_event,
    play_dialogue, screen_to_virtual,
)

BASE_DIR = Path(__file__).resolve().parent.parent
ROOM_PATH = BASE_DIR / "assets" / "bg" / "bg_game_blackboard.png"
CHAR_PATH = BASE_DIR / "assets" / "char" / "char_short_and_square_idle.png"   # 1920x1080，載入時裁掉透明邊
ACHIEVEMENT_ID = "big_curve"
DIALOGUE = "selfie_intro"
DIALOGUE_END = "selfie_end"           # 上傳完成後
DIALOGUE_FAIL = "selfie_fail"         # 時間到

# ===== 可以改的設定 =====
WORDS = ["Calc", "dyy", "under\n40"]   # 黑板上的字，由左到右剛好三組；太長就用 \n 換行，最多兩行，每行最好 6 個字以內
SECONDS = 60                           # 時間限制
TEXT = {
    "title": "黑板前自拍", "intro": "黑板上的字快要被擦掉了。\n一分鐘內，幫他喬好角度，每組字都拍一張。\n拖曳畫面移動手機，把圓點拉到中間轉正。",
    "start": "開始",
    "play": "喬到背後的字露出來，再拍。", "cut": "字沒有拍完整。", "noChar": "他的臉被切到了。", "blocked": "字被他擋住了。",
    "tilt": "拍歪了，把圓點拉到中間。", "none": "沒有拍到黑板上的字。", "again": "這組字已經拍過了。",
    "winTitle": "全部拍到了", "win": "黑板上的字都留在自拍裡了。", "loseTitle": "時間到", "retry": "再試一次", "done": "繼續",
}
LEAVE_TEXT = "返回地圖"
UPLOAD = {"title": "上傳點名照片", "item": "自拍 {n}", "busy": "上傳中……", "done": "上傳完成！"}
UPLOAD_SEC = 0.9                       # 每張照片上傳多久
CONTROLS = "拖曳或用方向鍵移動，Q 和 E 轉動，空白鍵拍照　Esc 返回地圖"


def good_text(n):
    return f"拍到了！還有 {n} 組。" if n else "拍到了！"


def lose_text(n):
    return f"字被擦掉了，還差 {n} 張。"
# ========================

W, H, PAD = 520, 214, 110              # 教室圖大小；四周把邊緣延伸出去，手機歪了也看不到外面
VW, VH = 120, 170                      # 手機畫面看到的範圍
CW, CH = 93.5, 132                     # 角色大小
LEVEL = 6                              # 可以歪幾度
HOME = (260, 78)                       # 手臂放鬆時手機對著牆上的哪裡
Z = 5                                  # 一格 = 5 螢幕像素：手機畫面 600x850

# ---- 版面（1920x1080） ----
VIEW = pygame.Rect(0, 0, VW * Z, VH * Z)
PHONE = pygame.Rect(0, 0, VIEW.w + 28, VIEW.h + 58)    # 手機外框：左右下 14，上面 44（放鏡頭和時間）
PHONE.topleft = (300, (SCREEN_H - PHONE.h) // 2)
VIEW.topleft = (PHONE.x + 14, PHONE.y + 44)
RIGHT_X = 1420
SAY_RECT = pygame.Rect(0, 0, 780, 104)
SAY_RECT.center = (RIGHT_X, 380)
LEVEL_RECT = pygame.Rect(0, 0, 520, 80)
LEVEL_RECT.center = (RIGHT_X - 100, 560)
SNAP_RECT = pygame.Rect(0, 0, 200, 80)
SNAP_RECT.midleft = (LEVEL_RECT.right + 30, LEVEL_RECT.centery)
UPLOAD_BTN = pygame.Rect(0, 0, 300, 84)
UPLOAD_BTN.center = (RIGHT_X, 560)
SPAN = (LEVEL_RECT.w - 48) / 2 / 27    # 水平儀：每一度圓點移動幾 px

INK = (70, 40, 42)
PAPER = (246, 238, 221)
TAN = (199, 154, 104)
PINK = (224, 33, 138)
PURPLE = (122, 72, 119)
BG = (77, 47, 79)
OK_FILL = (233, 207, 164)
ARM_FILL = (99, 166, 43)
ARM_LINE = (10, 26, 148)

_cache = {}


# ---------------- 素材 ----------------
def _assets():
    if "room" in _cache:
        return _cache
    room = pygame.image.load(ROOM_PATH).convert()
    wall = pygame.Surface((W + PAD * 2, H + PAD * 2))
    # 教室圖放中間，四邊和四角用最外圈的像素拉長延伸
    for sx, sw, dx, dw in ((0, 1, 0, PAD), (0, W, PAD, W), (W - 1, 1, PAD + W, PAD)):
        for sy, sh, dy, dh in ((0, 1, 0, PAD), (0, H, PAD, H), (H - 1, 1, PAD + H, PAD)):
            part = room.subsurface((sx, sy, sw, sh))
            wall.blit(pygame.transform.scale(part, (dw, dh)), (dx, dy))
    art = pygame.image.load(CHAR_PATH).convert_alpha()
    art = art.subsurface(art.get_bounding_rect(min_alpha=1)).copy()
    _cache["room"] = room
    _cache["wall"] = wall
    _cache["char"] = pygame.transform.smoothscale(art, (round(CW * Z), CH * Z))
    small = pygame.transform.smoothscale(art, (math.ceil(CW), CH))       # 判斷字有沒有被擋住：一格一個值
    _cache["body"] = pygame.mask.from_surface(small, 128)
    bg = pygame.Surface((SCREEN_W, SCREEN_H))
    bg.fill(BG)
    for y in range(0, SCREEN_H + 33, 33):
        for x in range(0, SCREEN_W + 33, 33):
            pygame.draw.circle(bg, PURPLE, (x, y), 6)
    _cache["bg"] = bg
    _cache["fonts"] = {n: _make_font(n) for n in (32, 48, 64)}
    return _cache


def _rnd(x):
    return math.floor(x + 0.5)            # 跟 JavaScript 的 Math.round 一樣（Python 的 round 是銀行家捨入）


def _chalk(text, i):
    """粉筆字：用小字畫好、只留夠深的像素，再放大，才會跟像素畫一致。回傳一組字的資料。"""
    lines = text.split("\n")
    size = 22 if len(lines) > 1 else 40
    path = _find_font()

    def font_of(s):
        f = pygame.font.Font(str(path), s) if path else pygame.font.SysFont(None, s)
        f.bold = True
        return f

    font = font_of(size)
    while max(font.size(l)[0] for l in lines) > 78 and size > 12:
        size -= 1
        font = font_of(size)
    w = math.ceil(max(font.size(l)[0] for l in lines)) + 4
    lh = math.ceil(size * 1.1)
    h = math.ceil(size * 1.25) + lh * (len(lines) - 1)
    src = pygame.Surface((w, h), pygame.SRCALPHA)
    for n, line in enumerate(lines):
        s = font.render(line, True, (255, 255, 255))
        cy = h / 2 + (n - (len(lines) - 1) / 2) * lh
        src.blit(s, (2 + (w - 4 - s.get_width()) / 2, cy - s.get_height() / 2))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    y0, y1 = h, 0
    pixels = []                                           # 有粉筆的格子（判斷有沒有被擋住用）
    for y in range(h):
        for x in range(w):
            if src.get_at((x, y)).a <= 110:
                continue
            y0, y1 = min(y0, y), max(y1, y)
            dust = random.random()
            if dust > 0.05:
                out.set_at((x, y), (246, 238, 221) if dust > 0.22 else (203, 211, 198))
                pixels.append((x, y))
    cx = 116 + i * 144
    top = _rnd(74 - (y0 + y1) / 2)
    x = _rnd(cx - w / 2)
    return {"img": out, "x": x, "y": top, "pixels": pixels,
            "box": (x + 1, top + y0, w - 2, y1 - y0 + 1), "done": False}


# ---------------- 遊戲 ----------------
class Selfie:
    def __init__(self):
        self.a = _assets()
        self.fonts = self.a["fonts"]
        self.state = "intro"            # intro / play / won（等一下才出卡片）/ card_won / card_lost
        self.words = [_chalk(t, i) for i, t in enumerate(WORDS)]
        self.shots = [None] * len(WORDS)
        self.left = settings.diff("selfie_sec")     # 難度：settings.DIFFICULTY（SECONDS 是 normal 的值）
        self.clock_t = 0.0
        self.say = TEXT["play"]
        self.flash = 0.0
        self.won_wait = 0.0
        self.upload_t = 0.0
        self.home()
        self._bake()

    def home(self):
        self.cam = list(HOME)
        self.tilt = -14

    def begin(self):
        self.words = [_chalk(t, i) for i, t in enumerate(WORDS)]
        self._bake()
        self.shots = [None] * len(WORDS)
        self.left = settings.diff("selfie_sec")     # 難度：settings.DIFFICULTY（SECONDS 是 normal 的值）
        self.home()
        self.say = TEXT["play"]
        self.state = "play"

    def _bake(self):
        """牆＋粉筆字一次放大 Z 倍存起來（字在這一輪不會動）。"""
        wall = self.a["wall"].copy()
        for w in self.words:
            wall.blit(w["img"], (PAD + w["x"], PAD + w["y"]))
        self.wall_z = pygame.transform.scale_by(wall, Z)

    # ---- 角度與位置 ----
    def sway(self):
        t = self.clock_t
        return math.sin(t * 1.1) * 2.5, math.sin(t * 1.7) * 2, math.sin(t * 0.8) * 2.5

    def look(self):
        """手機現在對著哪裡：x, y（牆上的點）、roll（歪幾度）、fx, fy（他的中心和觸角頂端，從畫面中央量）。"""
        a, b, c = self.sway()
        return {"x": self.cam[0] + a, "y": self.cam[1] + b, "roll": self.tilt + c,
                "fx": -(self.cam[0] - HOME[0]) * 0.1 - a * 1.4, "fy": -22 - (self.cam[1] - HOME[1]) * 0.2 - b * 1.4}

    def turn(self, d):
        self.tilt = max(-24, min(24, self.tilt + d))

    def move(self, dx, dy):
        """手臂往旁邊移，手機也會跟著歪一點。"""
        x = self.cam[0]
        self.cam[0] = max(80, min(W - 80, self.cam[0] + dx))
        self.cam[1] = max(66, min(152, self.cam[1] + dy))
        self.turn((self.cam[0] - x) * 0.07)

    @staticmethod
    def on_screen(rect, v, m=0):
        x, y, w, h = rect
        a = math.radians(v["roll"])
        return all(abs(p * math.cos(a) - q * math.sin(a)) <= VW / 2 - m
                   and abs(p * math.sin(a) + q * math.cos(a)) <= VH / 2 - m
                   for p, q in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)))

    def blocks(self, w, v):
        """字有沒有超過 2% 被他擋住。"""
        body = self.a["body"]
        bw, bh = body.get_size()
        hid = 0
        for x, y in w["pixels"]:
            a = _rnd(w["x"] + x - v["x"] - v["fx"] + CW / 2)
            b = _rnd(w["y"] + y - v["y"] - v["fy"])
            if 0 <= a < bw and 0 <= b < bh and body.get_at((a, b)):
                hid += 1
        return hid > len(w["pixels"]) * 0.02

    # ---- 拍照 ----
    def shoot(self):
        if self.state != "play":
            return
        sfx.play("shutter")
        self.flash = 0.35
        v = self.look()

        def far(w):
            return abs(w["box"][0] + w["box"][2] / 2 - v["x"])

        w = min(self.words, key=far)
        bx, by, bw, bh = w["box"]
        if far(w) > 75 or by - v["y"] > VH / 2 or by + bh - v["y"] < -VH / 2:
            self.say = TEXT["none"]
        elif w["done"]:
            self.say = TEXT["again"]
        elif self.blocks(w, v):
            self.say = TEXT["blocked"]
        elif abs(v["roll"]) > LEVEL:
            self.say = TEXT["tilt"]
        elif not self.on_screen((bx - v["x"], by - v["y"], bw, bh), v, 1):
            self.say = TEXT["cut"]
        elif not self.on_screen((v["fx"] - 0.382 * CW, v["fy"] + 0.26 * CH, 0.826 * CW, 0.42 * CH), v, -5):
            self.say = TEXT["noChar"]
        else:
            w["done"] = True
            self.shots[self.words.index(w)] = self.render(v)
            rest = sum(not k["done"] for k in self.words)
            self.say = good_text(rest)
            sfx.play("drop")
            if not rest:
                self.state, self.won_wait = "won", 0.7

    # ---- 畫面 ----
    def render(self, v=None):
        """手機畫面（VIEW 大小）：牆、字、他、手臂，整個依 roll 轉。"""
        v = v or self.look()
        d = 2 * math.ceil(math.hypot(VIEW.w, VIEW.h) / 2) + 8
        half = d / 2
        world = pygame.Surface((d, d))
        world.blit(self.wall_z, (0, 0), pygame.Rect(_rnd((PAD + v["x"]) * Z - half), _rnd((PAD + v["y"]) * Z - half), d, d))
        world.blit(self.a["char"], (_rnd(half + (v["fx"] - CW / 2) * Z), _rnd(half + v["fy"] * Z)))
        self._arm(world, v, half)
        rot = pygame.transform.rotate(world, -v["roll"])
        view = pygame.Surface(VIEW.size)
        view.blit(rot, rot.get_rect(center=(VIEW.w / 2, VIEW.h / 2)))
        return view

    @staticmethod
    def _arm(surf, v, half):
        """他的手臂：從畫面角落伸出去拿手機。"""
        x, y = v["fx"] + 15, v["fy"] + CH * 0.76

        def bez(p0, p1, p2, p3, n=14):
            return [((1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t * t * p2[0] + t ** 3 * p3[0],
                     (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1])
                    for t in (k / n for k in range(n + 1))]

        pts = bez((x, y), (x + 14, y - 3), (x + 26, y - 14), (84, 26)) + bez(
            (84, 110), (x + 34, y + 26), (x + 16, y + 20), (x - 3, y + 13))
        pts = [(half + px * Z, half + py * Z) for px, py in pts]
        pygame.draw.polygon(surf, ARM_FILL, pts)
        lw = round(3.4 * Z)
        for a, b in zip(pts, pts[1:]):
            pygame.draw.line(surf, ARM_LINE, a, b, lw)
        for p in pts:
            pygame.draw.circle(surf, ARM_LINE, p, lw / 2)

    def start_upload(self):
        self.state, self.upload_t = "upload", 0.0

    def upload_done(self):
        return self.upload_t >= len(self.shots) * UPLOAD_SEC + 0.3

    def _draw_upload(self, canvas, mouse):
        """手機畫面變成上傳頁：三張照片依序上傳，傳完右邊出現「繼續」。"""
        f = self.fonts
        pygame.draw.rect(canvas, (250, 247, 240), VIEW)
        head = pygame.Rect(VIEW.x, VIEW.y, VIEW.w, 110)
        pygame.draw.rect(canvas, PINK, head)
        t = f[48].render(UPLOAD["title"], False, (255, 255, 255))
        canvas.blit(t, t.get_rect(center=head.center))
        for i, shot in enumerate(self.shots):
            y = head.bottom + 40 + i * 230
            thumb = pygame.Rect(VIEW.x + 36, y, 140, 198)
            pygame.draw.rect(canvas, INK, thumb.inflate(6, 6))
            if shot:
                canvas.blit(pygame.transform.smoothscale(shot, thumb.size), thumb)
            p = max(0.0, min(1.0, (self.upload_t - i * UPLOAD_SEC) / UPLOAD_SEC))
            name = f[32].render(UPLOAD["item"].format(n=i + 1), False, INK)
            canvas.blit(name, (thumb.right + 34, y + 40))
            bar = pygame.Rect(thumb.right + 34, y + 100, VIEW.right - thumb.right - 70, 26)
            pygame.draw.rect(canvas, (220, 210, 196), bar, border_radius=13)
            if p > 0:
                pygame.draw.rect(canvas, (99, 166, 43) if p >= 1 else PINK,
                                 (bar.x, bar.y, max(26, bar.w * p), bar.h), border_radius=13)
            pct = f[32].render("✓" if p >= 1 else f"{int(p * 100)}%", False, INK)
            canvas.blit(pct, pct.get_rect(topright=(bar.right, bar.bottom + 10)))
        done = self.upload_done()
        _box(canvas, SAY_RECT)
        ss = f[48].render(UPLOAD["done"] if done else UPLOAD["busy"], False, INK)
        canvas.blit(ss, ss.get_rect(center=SAY_RECT.center))
        if done:
            _button(canvas, UPLOAD_BTN, TEXT["done"], f[48], UPLOAD_BTN.collidepoint(mouse), go=True)

    def draw(self, canvas, mouse):
        f = self.fonts
        canvas.blit(self.a["bg"], (0, 0))
        if self.state == "upload":
            self._draw_phone(canvas)
            self._draw_upload(canvas, mouse)
            return
        self._draw_phone(canvas)
        canvas.blit(self.render(), VIEW)
        for i, shot in enumerate(self.shots):           # 左下角拍到的小圖
            r = pygame.Rect(VIEW.x + 15 + i * 60, VIEW.bottom - 15 - 72, 51, 72)
            pygame.draw.rect(canvas, PAPER, r.inflate(6, 6))
            if shot:
                canvas.blit(pygame.transform.smoothscale(shot, r.size), r)
            else:
                pygame.draw.rect(canvas, (60, 50, 52), r)
        if self.flash > 0:
            fl = pygame.Surface(VIEW.size)
            fl.fill((255, 255, 255))
            fl.set_alpha(int(230 * self.flash / 0.35))
            canvas.blit(fl, VIEW)
        s = max(0, math.ceil(self.left))
        ts = f[32].render(f"{s // 60}:{s % 60:02d}", False, (255, 255, 255))
        tr = ts.get_rect(midright=(PHONE.right - 30, PHONE.y + 22))
        if s <= 10:
            pygame.draw.rect(canvas, (200, 32, 47), tr.inflate(24, 4), border_radius=8)
        canvas.blit(ts, tr)

        # 右邊：說明、水平儀、拍照
        _box(canvas, SAY_RECT)
        from scenes.dialogue_scene import render_fit           # 英文較長：換兩行／縮字，不超出框
        ss = render_fit(self.say, 48, INK, SAY_RECT.w - 40, max_lines=2, max_h=SAY_RECT.h - 12)
        canvas.blit(ss, ss.get_rect(center=SAY_RECT.center))
        _box(canvas, LEVEL_RECT)
        mid = LEVEL_RECT.centerx
        pygame.draw.rect(canvas, INK, (LEVEL_RECT.x + 24, LEVEL_RECT.centery - 2, LEVEL_RECT.w - 48, 4))
        okw = LEVEL * 2 * SPAN
        ok = pygame.Rect(0, 0, okw, LEVEL_RECT.h - 16)
        ok.center = LEVEL_RECT.center
        pygame.draw.rect(canvas, OK_FILL, ok)
        pygame.draw.line(canvas, INK, ok.topleft, ok.bottomleft, 4)
        pygame.draw.line(canvas, INK, ok.topright, ok.bottomright, 4)
        roll = self.look()["roll"]
        dot = (mid + roll * SPAN, LEVEL_RECT.centery)
        pygame.draw.circle(canvas, INK, dot, 24)
        pygame.draw.circle(canvas, PINK if abs(roll) <= LEVEL else PURPLE, dot, 20)
        _button(canvas, SNAP_RECT, "拍照", f[48], SNAP_RECT.collidepoint(mouse), go=True)
        hint = render_fit(CONTROLS, 32, PAPER, 2 * (SCREEN_W - 30 - RIGHT_X), max_lines=2)
        canvas.blit(hint, hint.get_rect(midtop=(RIGHT_X, LEVEL_RECT.bottom + 120)))

        if self.state in ("intro", "card_won", "card_lost"):
            self._draw_card(canvas, mouse)

    @staticmethod
    def _draw_phone(canvas):
        pygame.draw.rect(canvas, (109, 106, 138), PHONE.inflate(8, 8), border_radius=43)
        pygame.draw.rect(canvas, (28, 20, 22), PHONE, border_radius=39)
        pygame.draw.circle(canvas, (12, 8, 9), (PHONE.centerx, PHONE.y + 22), 10)
        pygame.draw.circle(canvas, (74, 90, 138), (PHONE.centerx, PHONE.y + 22), 7)

    def card_buttons(self):
        """目前卡片上的按鈕：[(rect, 動作, 文字, 是否主要)]。"""
        main = {"intro": (TEXT["start"], "start"), "card_won": (TEXT["done"], "done"),
                "card_lost": (TEXT["retry"], "start")}[self.state]
        btns = [main]
        if self.state != "card_won":
            btns.append((LEAVE_TEXT, "leave"))
        out = []
        total = len(btns) * 300 + (len(btns) - 1) * 40
        x = SCREEN_W // 2 - total // 2
        for k, (label, action) in enumerate(btns):
            r = pygame.Rect(x + k * 340, 0, 300, 84)
            r.bottom = self._card_rect().bottom - 36
            out.append((r, action, label, k == 0))
        return out

    def _card_text(self):
        if self.state == "intro":
            return TEXT["title"], TEXT["intro"]
        if self.state == "card_won":
            return TEXT["winTitle"], TEXT["win"]
        return TEXT["loseTitle"], lose_text(sum(not w["done"] for w in self.words))

    def _card_rect(self):
        title, text = self._card_text()
        lines = _wrap(text, self.fonts[32], 900)
        album = any(self.shots) and self.state != "intro"
        h = 40 + 72 + 20 + len(lines) * 48 + 30 + (350 if album else 0) + 84 + 36
        r = pygame.Rect(0, 0, 1020, h)
        r.center = (SCREEN_W // 2, SCREEN_H // 2)
        return r

    def _draw_card(self, canvas, mouse):
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((40, 20, 40, 184))
        canvas.blit(shade, (0, 0))
        box = self._card_rect()
        _box(canvas, box)
        title, text = self._card_text()
        t = self.fonts[64].render(title, False, INK)
        canvas.blit(t, t.get_rect(midtop=(box.centerx, box.y + 40)))
        y = box.y + 40 + 72 + 20
        for line in _wrap(text, self.fonts[32], 900):
            s = self.fonts[32].render(line, False, INK)
            canvas.blit(s, s.get_rect(midtop=(box.centerx, y)))
            y += 48
        y += 30
        shots = [s for s in self.shots if s] if self.state != "intro" else []
        if shots:                                          # 拍到的照片排成拍立得
            n = len(shots)
            x0 = box.centerx - (n * 210 + (n - 1) * 30) // 2
            for k, shot in enumerate(shots):
                fig = pygame.Surface((210, 312), pygame.SRCALPHA)
                fig.fill((255, 255, 255))
                pygame.draw.rect(fig, INK, fig.get_rect(), 3)
                fig.blit(pygame.transform.smoothscale(shot, (190, 270)), (10, 10))
                fig = pygame.transform.rotozoom(fig, 2 if k % 2 == 0 else -1.5, 1)
                canvas.blit(fig, fig.get_rect(center=(x0 + k * 240 + 105, y + 156)))
        for r, _, label, main in self.card_buttons():
            _button(canvas, r, label, self.fonts[48], r.collidepoint(mouse), go=main)

    # ---- 每幀 ----
    def update(self, dt):
        self.flash = max(0.0, self.flash - dt)
        if self.state == "upload":
            before = self.upload_t
            self.upload_t += dt
            n = len(self.shots)
            for i in range(n):                                   # 每張傳完「叮」一聲，全部傳完再一聲
                if before < (i + 1) * UPLOAD_SEC <= self.upload_t:
                    sfx.play("success" if i == n - 1 else "pickup")
            return
        if self.state == "won":
            self.won_wait -= dt
            if self.won_wait <= 0:
                self.state = "card_won"
                sfx.play("success")
            return
        if self.state != "play":
            return
        self.clock_t += dt
        k = pygame.key.get_pressed()
        right = k[pygame.K_RIGHT] or k[pygame.K_d]
        left = k[pygame.K_LEFT] or k[pygame.K_a]
        down = k[pygame.K_DOWN] or k[pygame.K_s]
        up = k[pygame.K_UP] or k[pygame.K_w]
        self.move((right - left) * 110 * dt, (down - up) * 80 * dt)
        self.turn((k[pygame.K_e] - k[pygame.K_q]) * 22 * dt)
        self.left -= dt
        if self.left <= 0:
            self.left = 0
            self.state = "card_lost"
            sfx.play("timeout")


def _box(target, rect, fill=PAPER, b=4):
    """紙卡：墨色框，外面一圈淺棕、再一圈墨色。"""
    pygame.draw.rect(target, INK, rect.inflate(b * 4, b * 4))
    pygame.draw.rect(target, TAN, rect.inflate(b * 2, b * 2))
    pygame.draw.rect(target, fill, rect)
    pygame.draw.rect(target, INK, rect, b)


def _button(target, rect, text, font, hover, go=False):
    fill = PINK if go else PAPER
    if hover:
        fill = tuple(min(255, c + 30) for c in fill)
    _box(target, rect, fill)
    s = font.render(text, False, (255, 255, 255) if go else INK)
    target.blit(s, s.get_rect(center=rect.center))


def run_blackboard_photo():
    """玩黑板前自拍。三組都拍到、看完上傳畫面並按「繼續」回傳 True；Esc 或「返回地圖」回傳 False。"""
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    game = Selfie()
    pygame.key.stop_text_input()               # 避免中文輸入法吃掉 WASD、Q、E
    pygame.event.clear()
    mouse = (0, 0)
    drag = grab = None                         # 拖曳手機畫面／水平儀的上一個滑鼠位置
    clock.tick()
    while True:
        dt = min(0.05, clock.tick(60) / 1000)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if handle_window_event(event):
                continue
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if game.state in ("won", "card_won", "upload"):     # 已經全部拍到：算過關
                        return True
                    sfx.play("cancel")
                    return False
                if event.key in (pygame.K_SPACE, pygame.K_RETURN) and not event.mod & pygame.KMOD_ALT:
                    if game.state == "play":
                        game.shoot()
                    elif game.state in ("intro", "card_lost"):
                        game.begin()
                    elif game.state == "card_won":
                        game.start_upload()
                    elif game.state == "upload" and game.upload_done():
                        return True
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
                if drag:
                    game.move(-(mouse[0] - drag[0]) / Z, -(mouse[1] - drag[1]) / Z)
                    drag = mouse
                if grab:
                    game.turn((mouse[0] - grab[0]) / SPAN)
                    grab = mouse
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos is None:
                    continue
                mouse = pos
                if game.state in ("intro", "card_won", "card_lost"):
                    for r, action, _, _ in game.card_buttons():
                        if r.collidepoint(pos):
                            if action == "done":
                                game.start_upload()
                                break
                            if action == "leave":
                                sfx.play("cancel")
                                return False
                            game.begin()
                elif game.state == "upload":
                    if game.upload_done() and UPLOAD_BTN.collidepoint(pos):
                        return True
                elif game.state == "play":
                    if SNAP_RECT.collidepoint(pos):
                        game.shoot()
                    elif VIEW.collidepoint(pos):
                        drag = pos
                    elif LEVEL_RECT.collidepoint(pos):
                        grab = pos
                        roll = game.look()["roll"]
                        to = (pos[0] - LEVEL_RECT.centerx) / SPAN
                        if abs(to - roll) > 20 / SPAN:             # 點在離圓點遠的地方：圓點直接跳過去
                            game.turn(to - roll)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                drag = grab = None
            elif event.type == pygame.MOUSEWHEEL and game.state == "play":
                game.turn(-math.copysign(2, event.y) if event.y else 0)
            elif event.type == pygame.WINDOWFOCUSLOST:
                drag = grab = None
        if game.state != "play":
            drag = grab = None
        was = game.state
        game.update(dt)
        if was == "play" and game.state == "card_lost":          # 時間到：先播失敗對話，再出現卡片
            play_dialogue(DIALOGUE_FAIL)
            pygame.key.stop_text_input()
            pygame.event.clear()
            clock.tick()
            mouse = (0, 0)
        game.draw(canvas, mouse)
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


def play_blackboard_photo():
    """綜四彩蛋：對話 selfie_intro → 黑板前自拍 →（過關）對話 selfie_end。過關解鎖「大調分」並回傳 True。"""
    play_dialogue(DIALOGUE)
    won = run_blackboard_photo()
    pygame.event.clear()
    if won:
        play_dialogue(DIALOGUE_END)
        achievements.unlock(ACHIEVEMENT_ID)
    return won


if __name__ == "__main__":
    from scenes.dialogue_scene import init_display
    init_display("黑板前自拍")
    print("過關" if play_blackboard_photo() else "沒過")
    pygame.quit()
