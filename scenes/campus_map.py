"""校園大地圖：章節之間讓矮為方在清華校園裡走到下一個地點。

素材在 assets/map/（來自像素校園地圖素材包）：
    ground.png       地面底圖 944x752
    objects/*.png    建築、樹、路燈（依 depth 由小到大畫，角色用腳底 y 插進去，才能走到建築後面）
    collision.png    白色可走、黑色不能走，與地面同尺寸
    map.json         物件位置、起點、門口（doors）、館名（labels）

用法：
    from scenes.campus_map import walk_to
    walk_to("台達館")                                   # 從地圖起點走到台達館門口，按 E 進入後返回
    walk_to("湖畔碼頭", start="台達館", companions=True)  # 從台達館門口出發，巧巧和牛排在前面帶路
    walk_to("湖畔碼頭", start="化學館", objective="回成功湖補釣材料")   # 自訂上方的任務文字
    walk_to(["化學館", "湖畔碼頭"], start="化學館")      # 多個目的地：走進哪一個就回傳它的名字

操作：方向鍵／WASD 移動、Shift 跑步、E（或空白鍵、Enter）進門；也可以按住滑鼠，往游標方向走。
不是目標的門口不能進去，也沒有提示；巧巧和牛排帶路時在別的門口按 E，牛排會提醒方向。
大草坪上有一個跳動的音符（NAILONG_SPOT）：走近按 E（或點它）→ 彩蛋「我才是奶龍」對話＋音遊（scenes/rhythm_game.py），
玩完回到地圖原地。
綜四門口（SELFIE_DOOR）有一台跳動的相機：不是目的地時走近按 E（或點相機）→ 彩蛋「黑板前自拍」（scenes/blackboard_photo.py），玩完回到地圖原地。
"""
import json
import math
from collections import deque
import sys
from pathlib import Path

import pygame

from scenes import music, sfx
from scenes.dialogue_scene import (
    SCREEN_H, SCREEN_W, _make_font, _present, get_virtual_screen, handle_window_event,
    screen_to_virtual,
)

# ---------------- 路徑 ----------------
BASE_DIR = Path(__file__).resolve().parent.parent
MAP_DIR = BASE_DIR / "assets" / "map"
CHAR_DIR = BASE_DIR / "assets" / "char"
WALK_DIR = CHAR_DIR / "walk"

# ---------------- 可調整設定 ----------------
ZOOM = 3                          # 地圖像素放大倍率（整數，最近鄰）；1920/3 = 畫面看得到 640x360 的地圖
BGM = "campus"

WALK_SPEED = 62                   # px/秒（地圖像素）
RUN_SPEED = 130
FOOT_W, FOOT_H = 4, 3             # 只有腳底參與碰撞
SLIDE_REACH = 12                  # 撞到斜的路邊時，往兩側最多找幾 px 的空隙滑過去
WALK_FPS, RUN_FPS = 8, 12
DOOR_RADIUS = 20                  # 離門口多近可以按 E

PLAYER_H = 44                     # 矮為方在地圖上的高度（地圖像素；實際畫成 PLAYER_H*ZOOM 螢幕像素）
# 矮為方行走圖：assets/char/walk/short_and_square_<方向>_<0~3>.png，四張是一輪走路循環
# 每張都是同一個裁切框（860x1180），腳底中心固定在 WALK_FOOT，所以換幀時不會跳動
WALK_FOOT = (430, 1171)           # 腳底在行走圖裡的位置
WALK_BODY_H = 1163                # 行走圖裡角色本體（觸角到腳）的高度，用來換算縮放比例
IDLE_FRAME = {"right": 0, "left": 0, "down": 1, "up": 1}   # 站著不動時用哪一張
DOG_H = {"choco": 17, "steak": 22}   # 巧巧、牛排的高度（地圖像素；巧巧的走路圖是趴姿，比較矮）

# 巧巧、牛排帶路：沿著自動找到的路線走向目標，主角落後就停下來等
GUIDE_CELL = 4                    # 找路用的格子大小（地圖像素）
GUIDE_SPEED = 66                  # 一般帶路速度（比走路 62 稍快）
GUIDE_AHEAD = 40                  # 領先主角不到這個距離就加速（主角在跑）
GUIDE_FAR = 90                    # 領先超過這個距離就停下來等
GUIDE_STRAY = 110                 # 主角離路線超過這個距離，也停下來等
GUIDE_SPACING = 20                # 兩隻狗沿路線相隔多遠
GUIDE_BARK_MS = 3500              # 等人時多久叫一次
GUIDE_LINES = ["牛排：汪！這邊這邊！", "巧巧：汪！快跟上！", "牛排：成功湖在這個方向！"]
GUIDE_ARRIVE = "巧巧：汪！到了！前面就是湖畔碼頭！"

OBJECTIVE_SIZE = 40
LABEL_SIZE = 32
PROMPT_SIZE = 36
HINT_SIZE = 28
SAY_MS = 2600                     # 在錯的門口說的話停留多久

TEXT = (255, 255, 255)
ACCENT = (255, 230, 150)
OUTLINE = (40, 24, 26)
PANEL_BG = (10, 10, 25, 200)
BORDER = (180, 180, 255)
HINT = "方向鍵／WASD 移動　Shift 跑步　E 進入　也可以按住滑鼠走路"

# 紅色定位圖釘（程式畫的，不用圖檔）：只用在成功湖、化學館的「去大地圖」按鈕；地圖上的目的地仍是黃色箭頭
PIN_H = 84                        # 圖釘原始高度（螢幕像素；按鈕裡會再縮放）
PIN_LEFT = (236, 32, 36)          # 左半邊（亮）
PIN_RIGHT = (206, 12, 18)         # 右半邊（暗）
PIN_RING = (244, 96, 96)          # 中間的淡紅圈
PIN_EDGE = (110, 0, 6)            # 外框

# 巧巧和牛排帶路時，在不是目標的門口按 E
COMPANION_LINES = "牛排：汪！不是這裡啦！成功湖在南邊！"
# 沒有狗帶路時，在不是目標的門口按 E（每個門口都一樣，才不會洩漏哪棟是答案）
NOT_TARGET_TEXT = "現在還不用進去"

# 底片碎片（scenes/film_puzzle.py）
FILM_MAIN_AT = 0.45               # 主要那疊放在帶路路線的哪裡（0 = 起點，1 = 終點）
FILM_AUTO_RADIUS = 14             # 主要那疊：走到這麼近自動撿起
FILM_PICK_RADIUS = 22             # 散落的碎片：離多近可以按 E／點它撿起
FILM_ICON = 16                    # 地上碎片的大小（地圖像素）
FILM_BUTTON = pygame.Rect(0, 0, 96, 96)
FILM_BUTTON.bottomleft = (24 + 190, SCREEN_H - 24)   # 左邊留給「底片 n/16」文字
FILM_SOLVED = "__film_solved__"   # walk_to 的回傳值：在大地圖上把底片拼好了
FILM_PICK_TEXT = "按 E 撿起底片碎片（也可以點它）"
FILM_GOT_TEXT = "獲得底片碎片（{n}/16）"
FILM_OBJECTIVE = "找齊散落的底片碎片（{n}/16）"
FILM_OBJECTIVE_DONE = "拼好底片，看看上面是哪裡"

# 大草坪彩蛋「我才是奶龍」（scenes/rhythm_game.py）
NAILONG_SPOT = (605, 350)         # 大草坪中間偏下（地圖座標；館名「大草坪」在 y=298，避開它）
NAILONG_RADIUS = 22               # 離多近可以按 E
NAILONG_PROMPT = "按 E 聽聽看是什麼聲音（也可以點音符）"
NAILONG_COLOR = (255, 214, 90)

# 綜四彩蛋「黑板前自拍」（scenes/blackboard_photo.py）
SELFIE_DOOR = "綜四"
SELFIE_COLOR = (255, 150, 200)    # 門口上方一跳一跳的相機（跟大草坪的音符一樣，一直都在）

# 每個目標的任務說明
OBJECTIVES = {
    "劉炯朗館": "上機考快開始了！前往劉炯朗館",
    "湖畔碼頭": "跟著巧巧和牛排，前往成功湖的湖畔碼頭",
    "化學館": "帶著材料前往化學館",
}
# --------------------------------------------

DIRS = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}
KEYS = {
    pygame.K_UP: "up", pygame.K_w: "up", pygame.K_DOWN: "down", pygame.K_s: "down",
    pygame.K_LEFT: "left", pygame.K_a: "left", pygame.K_RIGHT: "right", pygame.K_d: "right",
}

_cache = {}


# ---------------- 素材 ----------------
def _load_map():
    if "map" in _cache:
        return _cache["map"]
    with open(MAP_DIR / "map.json", encoding="utf-8") as f:
        data = json.load(f)
    # 地圖素材一次放大 ZOOM 倍（最近鄰）存起來，每幀直接畫在 1920x1080 畫布上；
    # 角色則用原始立繪縮到螢幕大小，不會被放大成馬賽克
    def zoomed(img):
        return pygame.transform.scale_by(img, ZOOM)

    ground = zoomed(pygame.image.load(MAP_DIR / "ground.png").convert())
    images = {}
    for o in data["objects"]:
        if o["image"] not in images:
            images[o["image"]] = zoomed(pygame.image.load(MAP_DIR / "objects" / o["image"]).convert_alpha())
    objects = sorted(data["objects"], key=lambda o: o["depth"])

    col = pygame.image.load(MAP_DIR / "collision.png").convert()
    w, h = col.get_size()
    walkable = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            walkable[y * w + x] = col.get_at((x, y))[0] >= 128
    result = {
        "w": data["width"], "h": data["height"], "start": data["start"],
        "doors": {d["name"]: d for d in data["doors"]}, "labels": data["labels"],
        "ground": ground, "images": images, "objects": objects,
        "walkable": walkable, "col_w": w, "col_h": h,
    }
    _cache["map"] = result
    return result


def _char_sprite(name, height, flip=False):
    """從 char_<name>_walk.png 裁掉透明邊，縮成地圖上的小人（height 是螢幕像素）。巧巧、牛排用。"""
    key = (name, height, flip)
    if key not in _cache:
        img = pygame.image.load(CHAR_DIR / f"char_{name}_walk.png").convert_alpha()
        img = img.subsurface(img.get_bounding_rect(min_alpha=8)).copy()
        w = max(1, round(img.get_width() * height / img.get_height()))
        img = pygame.transform.smoothscale(img, (w, height))
        _cache[key] = pygame.transform.flip(img, True, False) if flip else img
    return _cache[key]


def _walk_frames(height):
    """矮為方四個方向的行走圖，回傳 ({方向: [Surface x4]}, 腳底在縮小後圖裡的位置)。"""
    key = ("walk", height)
    if key not in _cache:
        scale = height / WALK_BODY_H
        frames = {}
        for d in DIRS:
            frames[d] = []
            for k in range(4):
                img = pygame.image.load(WALK_DIR / f"short_and_square_{d}_{k}.png").convert_alpha()
                frames[d].append(pygame.transform.smoothscale_by(img, scale))
        _cache[key] = (frames, (round(WALK_FOOT[0] * scale), round(WALK_FOOT[1] * scale)))
    return _cache[key]


def _pin_sprite():
    """紅色定位圖釘：上圓下尖、右半邊較暗、中間淡紅圈裡有白色圓點。先畫 4 倍大再縮小，邊緣比較平滑。"""
    if "pin" in _cache:
        return _cache["pin"]
    k = 4
    h = PIN_H * k
    w = int(PIN_H * 0.74) * k
    surf = pygame.Surface((w, h), pygame.SRCALPHA)

    def drop(r, cx, cy, tip_y):
        d = tip_y - cy
        spread = math.acos(min(1.0, r / d))         # 切點和「正下方」相差的角度
        start = math.pi / 2 + spread
        steps = 48
        arc = [(cx + r * math.cos(start + (2 * math.pi - 2 * spread) * i / steps),
                cy + r * math.sin(start + (2 * math.pi - 2 * spread) * i / steps)) for i in range(steps + 1)]
        return [(cx, tip_y)] + arc

    edge = 3 * k
    r = w / 2 - edge
    cx, cy = w / 2, r + edge
    pygame.draw.polygon(surf, PIN_EDGE, drop(r + edge, cx, cy, h - 1))
    body = drop(r, cx, cy, h - 1 - edge * 2)
    pygame.draw.polygon(surf, PIN_LEFT, body)
    right = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.polygon(right, PIN_RIGHT, body)
    surf.blit(right, (cx, 0), pygame.Rect(cx, 0, w - cx, h))
    pygame.draw.circle(surf, PIN_RING, (cx, cy), r * 0.56)
    pygame.draw.circle(surf, (255, 255, 255), (cx, cy), r * 0.36)
    _cache["pin"] = pygame.transform.smoothscale(surf, (w // k, h // k))
    return _cache["pin"]


MAP_BUTTON_SIZE = 96               # 成功湖、化學館的「去大地圖」圖釘按鈕（正方形）


def map_button_rect(corner):
    """圖釘按鈕的位置：corner 是 "topright" 或 "bottomright"（離畫面邊緣 24px）。"""
    r = pygame.Rect(0, 0, MAP_BUTTON_SIZE, MAP_BUTTON_SIZE)
    if corner == "topright":
        r.topright = (SCREEN_W - 24, 24)
    else:
        r.bottomright = (SCREEN_W - 24, SCREEN_H - 24)
    return r


def draw_map_button(target, rect, hover):
    """「去大地圖」按鈕：深色圓角框裡一個紅色圖釘（滑鼠移上去會跳一下），框的左邊寫「大地圖」。"""
    box = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(box, (70, 50, 20, 240) if hover else (10, 10, 25, 200), box.get_rect(), border_radius=16)
    pygame.draw.rect(box, ACCENT if hover else BORDER, box.get_rect(), 3, border_radius=16)
    target.blit(box, rect)
    pin = _pin_sprite()
    scale = (rect.height - 22) / pin.get_height()
    pin = pygame.transform.smoothscale(pin, (round(pin.get_width() * scale), round(pin.get_height() * scale)))
    lift = 4 if hover else 0
    target.blit(pin, pin.get_rect(center=(rect.centerx, rect.centery - lift)))
    if "map_btn_font" not in _cache:
        _cache["map_btn_font"] = _make_font(32)
    label = _outlined(_cache["map_btn_font"], "大地圖", ACCENT if hover else TEXT, 2)
    target.blit(label, label.get_rect(midright=(rect.left - 12, rect.centery)))


def _outlined(font, text, color, px=3):
    base = font.render(text, False, color)
    edge = font.render(text, False, OUTLINE)
    surf = pygame.Surface((base.get_width() + px * 2, base.get_height() + px * 2), pygame.SRCALPHA)
    for dx in range(-px, px + 1, px):
        for dy in range(-px, px + 1, px):
            if dx or dy:
                surf.blit(edge, (px + dx, px + dy))
    surf.blit(base, (px, px))
    return surf


# ---------------- 移動（移植自素材包 code/movement.js） ----------------
class Mover:
    def __init__(self, is_blocked, x, y):
        self.is_blocked = is_blocked
        self.x, self.y = float(x), float(y)
        self.dir = "down"
        self.moving = False
        self.frame = 0
        self._side = 1
        self._clock = 0.0

    def hits(self, x, y):
        half = FOOT_W / 2
        for fx in (-half, 0, half):
            for fy in (-FOOT_H, -1):
                if self.is_blocked(x + fx, y + fy):
                    return True
        return False

    def _slide(self, dx, dy, dist):
        """撞到斜的路邊：往兩側找最近、前方有空地的位置滑過去。"""
        flat = abs(dx) > abs(dy)
        s = math.copysign(1, dx if flat else dy)

        def at(ahead, off):
            return (self.x + ahead * s, self.y + off) if flat else (self.x + off, self.y + ahead * s)

        best = None
        for t in (self._side, -self._side):
            for k in range(1, SLIDE_REACH + 1):
                if self.hits(*at(0, k * t)):
                    break
                if not self.hits(*at(3, k * t)):
                    if best is None or k < best[0] - 4:
                        best = (k, t)
                    break
        if best is None:
            return
        k, t = best
        self._side = t
        nx, ny = at(0, min(dist, k) * t)
        if not self.hits(nx, ny):
            self.x, self.y = nx, ny

    def step(self, dt, dx, dy, run):
        length = math.hypot(dx, dy)
        self.moving = False
        if not length:
            self.frame = 0
            return
        dist = (RUN_SPEED if run else WALK_SPEED) * min(dt, 0.05)
        dx, dy = dx * dist / length, dy * dist / length
        if abs(dx) > abs(dy):
            self.dir = "left" if dx < 0 else "right"
        else:
            self.dir = "up" if dy < 0 else "down"
        x0, y0 = self.x, self.y
        if not self.hits(self.x + dx, self.y):
            self.x += dx
        if not self.hits(self.x, self.y + dy):
            self.y += dy
        if math.hypot(self.x - x0, self.y - y0) < dist * 0.3:
            self._slide(dx, dy, dist)
        self.moving = (self.x, self.y) != (x0, y0)
        self._clock += dt * (RUN_FPS if run else WALK_FPS)
        self.frame = 1 + int(self._clock) % 4 if self.moving else 0     # 0 站立，1~4 走路循環


# ---------------- 場景 ----------------
class CampusMap:
    def __init__(self, target, start=None, companions=False, objective=None, film=False, arrow_delay=None,
                 hints=None, hint_elapsed=0.0):
        self.m = _load_map()
        self.targets = [target] if isinstance(target, str) else list(target)
        self.target = self.targets[0]         # 主要目的地（任務文字、帶路的狗用這個）
        self.entered = None                   # 最後走進哪個目的地
        self.objective = objective or OBJECTIVES.get(self.target, f"前往{self.target}")
        self.arrow_delay = arrow_delay or {}  # {目的地: 幾秒後才出現箭頭}（inf = 不出現）
        self.hints = hints or []              # [(累計秒數, 提示)]：時間到了在任務欄下方顯示最新的一個
        self.hint_elapsed = hint_elapsed      # 之前已經在大地圖上待了幾秒（這次接著算）
        self.film = film                      # 顯示／撿底片碎片、左下角「底片」按鈕
        self.film_main = None                 # 主要那疊在地上的位置（只有帶路時）
        self.near_piece = None
        self.near_nailong = False             # 站在大草坪的音符旁邊
        self.pending = []                     # 要在地圖迴圈裡處理的事：("dialogue", 名稱) / ("puzzle",) / ("nailong",) / ("selfie",)
        if isinstance(start, (tuple, list)):
            sx, sy = start
        else:
            door = self.m["doors"].get(start) if start else None
            sx, sy = (door["x"], door["y"]) if door else (self.m["start"]["x"], self.m["start"]["y"])
        self.hero = Mover(self._blocked, sx, sy)
        self.view_w, self.view_h = SCREEN_W / ZOOM, SCREEN_H / ZOOM
        self.cam = [0.0, 0.0]
        self.near = None
        self.mouse = (0, 0)
        self.say_text, self.say_until = None, 0
        self.done = False
        self.time = 0.0
        # 帶路的狗（牛排在前、巧巧在後）
        self.guides = ["steak", "choco"] if companions else []
        if self.guides:
            goal = self.m["doors"][target]
            self.path = self._find_path((sx, sy), (goal["x"], goal["y"]))
            self.path_len = [0.0]
            for (ax, ay), (bx, by) in zip(self.path, self.path[1:]):
                self.path_len.append(self.path_len[-1] + math.hypot(bx - ax, by - ay))
            self.guide_s = min(GUIDE_SPACING + 16, self.path_len[-1])   # 領頭的狗沿路線走了多遠
            self.guide_moving = False
            self.guide_arrived = False
            self.next_bark = 0
            if film:
                self.film_main = self._path_point(self.path_len[-1] * FILM_MAIN_AT)[0]
        self.fonts = {k: _make_font(v) for k, v in (
            ("obj", OBJECTIVE_SIZE), ("label", LABEL_SIZE), ("prompt", PROMPT_SIZE), ("hint", HINT_SIZE))}
        self.hint_surf = None
        self.label_surfs = [(l, _outlined(self.fonts["label"], l["name"], TEXT)) for l in self.m["labels"]]
        self._update_camera()

    def _blocked(self, x, y):
        xi, yi = int(x), int(y)
        if not (0 <= xi < self.m["col_w"] and 0 <= yi < self.m["col_h"]):
            return True
        return not self.m["walkable"][yi * self.m["col_w"] + xi]

    def _find_path(self, start, goal):
        """在碰撞圖上用 BFS 找一條從 start 到 goal 的路（每 GUIDE_CELL 像素一格），回傳點的 list。"""
        c = GUIDE_CELL
        gw, gh = self.m["w"] // c, self.m["h"] // c
        free = lambda gx, gy: 0 <= gx < gw and 0 <= gy < gh and not self.hero.hits(gx * c + c / 2, gy * c + c / 2)

        def snap(x, y):
            gx, gy = int(x // c), int(y // c)
            for r in range(0, 8):
                for dx in range(-r, r + 1):
                    for dy in range(-r, r + 1):
                        if free(gx + dx, gy + dy):
                            return gx + dx, gy + dy
            return gx, gy

        s, g = snap(*start), snap(*goal)
        parent = {s: None}
        queue = deque([s])
        while queue:
            cur = queue.popleft()
            if cur == g:
                break
            x, y = cur
            for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1),
                        (x + 1, y + 1), (x - 1, y - 1), (x + 1, y - 1), (x - 1, y + 1)):
                if nxt not in parent and free(*nxt) and free(nxt[0], y) and free(x, nxt[1]):
                    parent[nxt] = cur
                    queue.append(nxt)
        if g not in parent:                     # 找不到路：直接走直線
            return [start, goal]
        cells = []
        cur = g
        while cur:
            cells.append(cur)
            cur = parent[cur]
        cells.reverse()
        return [start] + [(x * c + c / 2, y * c + c / 2) for x, y in cells[1:-1]] + [goal]

    def _path_point(self, dist):
        """路線上走了 dist 的位置，以及那一段的方向 (dx, dy)。"""
        dist = max(0.0, min(dist, self.path_len[-1]))
        i = 0
        while i < len(self.path) - 2 and self.path_len[i + 1] < dist:
            i += 1
        (ax, ay), (bx, by) = self.path[i], self.path[i + 1]
        seg = self.path_len[i + 1] - self.path_len[i] or 1
        k = (dist - self.path_len[i]) / seg
        return (ax + (bx - ax) * k, ay + (by - ay) * k), (bx - ax, by - ay)

    def _update_guides(self, dt):
        """領頭的狗依主角在路線上的進度決定要走、加速還是停下來等。"""
        hx, hy = self.hero.x, self.hero.y
        near_d, near_s = min((math.hypot(px - hx, py - hy), self.path_len[i])
                             for i, (px, py) in enumerate(self.path))
        lead = self.guide_s - near_s
        now = pygame.time.get_ticks()
        if near_d > GUIDE_STRAY or lead > GUIDE_FAR:
            speed = 0
            if now >= self.next_bark and not self.guide_arrived:
                self._say(GUIDE_LINES[(now // GUIDE_BARK_MS) % len(GUIDE_LINES)])
                self.next_bark = now + GUIDE_BARK_MS
        elif lead < GUIDE_AHEAD:
            speed = RUN_SPEED
        else:
            speed = GUIDE_SPEED
        before = self.guide_s
        self.guide_s = min(self.path_len[-1], self.guide_s + speed * dt)
        self.guide_moving = self.guide_s > before
        if not self.guide_arrived and self.guide_s >= self.path_len[-1]:
            self.guide_arrived = True
            self._say(GUIDE_ARRIVE)

    def _say(self, text):
        self.say_text, self.say_until = text, pygame.time.get_ticks() + SAY_MS

    def _update_camera(self):
        w, h = self.m["w"], self.m["h"]
        self.cam[0] = max(0, min(w - self.view_w, self.hero.x - self.view_w / 2))
        self.cam[1] = max(0, min(h - self.view_h, self.hero.y - 12 - self.view_h / 2))

    # ---- 輸入 ----
    def try_enter(self):
        if self.near_piece is not None:
            self.pick_piece()
            return
        if self.near_nailong:
            self.pending.append(("nailong",))
            return
        if not self.near:
            return
        name = self.near["name"]
        if name in self.targets:
            self.entered = name
            self.done = True
            return
        if name == SELFIE_DOOR:
            self.pending.append(("selfie",))
            return
        self._say(COMPANION_LINES if self.guides else NOT_TARGET_TEXT)

    # ---- 底片碎片 ----
    def _pieces_on_ground(self):
        """回傳 [(名稱, x, y, 碎片編號)]：還沒撿的碎片。散落的 4 塊要先撿到主要那疊才會出現。"""
        from scenes import film_puzzle as fp
        if not self.film:
            return []
        out = []
        if not fp.state["main"]:
            if self.film_main:
                out.append(("main", *self.film_main, None))     # None = 整疊（畫整張底片縮圖）
            return out
        for i, (x, y, tile) in enumerate(fp.state["spots"]):
            if i not in fp.state["found"]:
                out.append((i, x, y, tile))
        return out

    def pick_piece(self, name=None):
        from scenes import film_puzzle as fp
        name = self.near_piece if name is None else name
        if name == "main":
            fp.collect_main()
            self.pending.append(("dialogue", "film_first_piece"))   # 對話中「這是……底片？」之後在畫面中央展示底片
        else:
            fp.collect(name)
        self.near_piece = None
        sfx.play("pickup")
        self._say(FILM_GOT_TEXT.format(n=fp.count()))
        if fp.complete() and not fp.state["solved"]:
            self.pending.append(("puzzle",))

    def piece_at_screen(self, pos):
        """滑鼠點到的碎片（只有靠近的那塊能點）。"""
        if self.near_piece is None:
            return None
        for name, x, y, _ in self._pieces_on_ground():
            if name == self.near_piece:
                sx, sy = self._to_screen(x, y)
                r = pygame.Rect(0, 0, FILM_ICON * ZOOM + 40, FILM_ICON * ZOOM + 40)
                r.center = (sx, sy - FILM_ICON * ZOOM // 2)
                if r.collidepoint(pos):
                    return name
        return None

    def current_objective(self):
        if self.film and not self.guides:
            from scenes import film_puzzle as fp
            if not fp.state["solved"]:
                return FILM_OBJECTIVE_DONE if fp.complete() else FILM_OBJECTIVE.format(n=fp.count())
        return self.objective

    def update(self, dt, pointer, run):
        self.time += dt
        if pointer:
            tx, ty = pointer[0] / ZOOM + self.cam[0], pointer[1] / ZOOM + self.cam[1]
            dx, dy = tx - self.hero.x, ty - self.hero.y
            if math.hypot(dx, dy) < 5:
                dx = dy = 0
            run = run or math.hypot(dx, dy) > 90
        else:
            pressed = pygame.key.get_pressed()
            dx = dy = 0
            for key, d in KEYS.items():
                if pressed[key]:
                    dx += DIRS[d][0]
                    dy += DIRS[d][1]
            dx, dy = max(-1, min(1, dx)), max(-1, min(1, dy))
        self.hero.step(dt, dx, dy, run)
        if self.guides:
            self._update_guides(dt)
        self.near_piece = None
        for name, x, y, _ in self._pieces_on_ground():
            dist = math.hypot(x - self.hero.x, y - self.hero.y)
            if name == "main" and dist < FILM_AUTO_RADIUS:
                self.pick_piece("main")                 # 必經路上的那疊：走到就自動撿起
                break
            if name != "main" and dist < FILM_PICK_RADIUS:
                self.near_piece = name
        self.near_nailong = math.hypot(NAILONG_SPOT[0] - self.hero.x, NAILONG_SPOT[1] - self.hero.y) < NAILONG_RADIUS
        self.near = min(
            (d for d in self.m["doors"].values()
             if math.hypot(d["x"] - self.hero.x, d["y"] - self.hero.y) < DOOR_RADIUS),
            key=lambda d: math.hypot(d["x"] - self.hero.x, d["y"] - self.hero.y), default=None)
        self._update_camera()

    # ---- 繪製 ----
    def _cam_px(self):
        """鏡頭位置（螢幕像素）。地圖和角色都用同一個整數偏移，移動時才不會互相抖動。"""
        return round(self.cam[0] * ZOOM), round(self.cam[1] * ZOOM)

    def _draw_actor(self, surf, sprite, x, y, bob, foot=None, shadow_w=None):
        """foot：腳底在 sprite 裡的位置（預設底部中央）。"""
        cx, cy = self._cam_px()
        px, py = round(x * ZOOM) - cx, round(y * ZOOM) - cy
        shadow = pygame.Rect(0, 0, shadow_w or max(24, sprite.get_width() * 2 // 3), 9)
        shadow.center = (px, py)
        pygame.draw.ellipse(surf, (70, 40, 42), shadow)
        fx, fy = foot or (sprite.get_width() // 2, sprite.get_height())
        surf.blit(sprite, (px - fx, py - fy - bob * ZOOM))

    def _actors(self):
        """回傳 [(腳底 y, 畫的函式)]，和建築一起依 depth 排序。"""
        h = self.hero
        frames, foot = _walk_frames(PLAYER_H * ZOOM)
        hero_img = frames[h.dir][h.frame - 1 if h.frame else IDLE_FRAME[h.dir]]
        actors = [(h.y, lambda s: self._draw_actor(s, hero_img, h.x, h.y, 0, foot, shadow_w=22 * ZOOM))]
        for i, name in enumerate(self.guides):
            (fx, fy), (ddx, _) = self._path_point(self.guide_s - i * GUIDE_SPACING)
            # 巧巧的圖頭朝左，往右走時翻過來；牛排是正面，不用翻
            img = _char_sprite(name, DOG_H[name] * ZOOM, flip=(name == "choco" and ddx > 0))
            fbob = 1 if self.guide_moving and int(self.time * 10 + i * 3) % 2 else 0
            actors.append((fy, lambda s, img=img, fx=fx, fy=fy, b=fbob: self._draw_actor(s, img, fx, fy, b)))
        actors.append((NAILONG_SPOT[1], self._draw_nailong))   # 大草坪的音符跟角色一起依腳底 y 排前後
        actors.append((self.m["doors"][SELFIE_DOOR]["y"], self._draw_selfie))
        return sorted(actors, key=lambda a: a[0])

    def draw(self, canvas):
        cx, cy = self._cam_px()
        canvas.blit(self.m["ground"], (0, 0), pygame.Rect(cx, cy, SCREEN_W, SCREEN_H))
        actors = self._actors()
        ai = 0
        screen_rect = canvas.get_rect()
        for o in self.m["objects"]:
            while ai < len(actors) and o["depth"] > actors[ai][0]:
                actors[ai][1](canvas)
                ai += 1
            pos = (o["x"] * ZOOM - cx, o["y"] * ZOOM - cy)
            if screen_rect.colliderect((*pos, o["width"] * ZOOM, o["height"] * ZOOM)):
                canvas.blit(self.m["images"][o["image"]], pos)
        for _, draw in actors[ai:]:
            draw(canvas)
        self._draw_pieces(canvas)                       # 碎片畫在建築上面，才不會被擋住看不到
        self._draw_hud(canvas)

    def _draw_pieces(self, canvas):
        """地上的底片碎片：一閃一閃的光芒＋碎片小圖。"""
        from scenes import film_puzzle as fp
        for name, x, y, tile in self._pieces_on_ground():
            sx, sy = self._to_screen(x, y)
            if not (-100 < sx < SCREEN_W + 100 and -100 < sy < SCREEN_H + 100):
                continue
            size = FILM_ICON * ZOOM
            key = ("film_tile", tile, size)
            if key not in _cache:
                _cache[key] = (fp.tile_image(tile, size) if tile is not None
                               else pygame.transform.scale(fp._load_image(), (size, size)))
            bob = math.sin(self.time * 3 + x) * 4
            cy = sy - size // 2 + bob
            glow = 0.5 + 0.5 * math.sin(self.time * 5 + y)
            r = int(size * (0.9 + 0.35 * glow))
            halo = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(halo, (255, 240, 170, int(60 + 80 * glow)), (r, r), r)
            canvas.blit(halo, (sx - r, cy - r))
            img = _cache[key]
            rect = img.get_rect(center=(sx, cy))
            pygame.draw.rect(canvas, OUTLINE, rect.inflate(8, 8))
            canvas.blit(img, rect)
            for k in range(4):                                  # 十字星光
                a = self.time * 2 + k * math.pi / 2
                L = size * (0.75 + 0.3 * glow)
                pygame.draw.line(canvas, (255, 250, 210), (sx, cy),
                                 (sx + math.cos(a) * L, cy + math.sin(a) * L), 3)
            canvas.blit(img, rect)

    def _nailong_rect(self):
        sx, sy = self._to_screen(*NAILONG_SPOT)
        bob = math.sin(self.time * 4) * 8
        r = pygame.Rect(0, 0, 64, 84)
        r.midbottom = (sx, sy - 10 + bob)
        return r

    def nailong_at_screen(self, pos):
        """滑鼠點到大草坪的音符（要站在旁邊才算）。"""
        return self.near_nailong and self._nailong_rect().inflate(40, 40).collidepoint(pos)

    def _draw_nailong(self, canvas):
        """大草坪上一跳一跳、會發光的黃色音符。"""
        r = self._nailong_rect()
        if not canvas.get_rect().colliderect(r.inflate(200, 200)):
            return
        glow = 0.5 + 0.5 * math.sin(self.time * 5)
        rad = int(56 + 14 * glow)
        halo = pygame.Surface((rad * 2, rad * 2), pygame.SRCALPHA)
        pygame.draw.circle(halo, (*NAILONG_COLOR, int(50 + 60 * glow)), (rad, rad), rad)
        canvas.blit(halo, (r.centerx - rad, r.centery - rad))
        head = pygame.Rect(0, 0, 40, 30)                         # 八分音符：符頭、符桿、符尾
        head.bottomleft = (r.x + 2, r.bottom)
        stem = pygame.Rect(head.right - 7, r.y, 7, r.h - 14)
        for color, grow in ((OUTLINE, 5), (NAILONG_COLOR, 0)):
            pygame.draw.ellipse(canvas, color, head.inflate(grow * 2, grow * 2))
            pygame.draw.rect(canvas, color, stem.inflate(grow * 2, grow * 2))
            flag = [(stem.right, stem.y), (stem.right + 26 + grow, stem.y + 22), (stem.right + 18 + grow, stem.y + 46),
                    (stem.right + 6, stem.y + 30)]
            pygame.draw.polygon(canvas, color, flag)

    def _selfie_rect(self):
        d = self.m["doors"][SELFIE_DOOR]
        sx, sy = self._to_screen(d["x"], d["y"])
        bob = math.sin(self.time * 4 + 1.5) * 8
        r = pygame.Rect(0, 0, 76, 56)
        r.midbottom = (sx, sy - 16 + bob)
        return r

    def selfie_at_screen(self, pos):
        """滑鼠點到綜四門口的相機（要站在門口旁邊、而且綜四不是目的地才算）。"""
        return (self.near is not None and self.near["name"] == SELFIE_DOOR and SELFIE_DOOR not in self.targets
                and self._selfie_rect().inflate(40, 40).collidepoint(pos))

    def _draw_selfie(self, canvas):
        """綜四門口上方一跳一跳、會發光的粉紅色相機。"""
        r = self._selfie_rect()
        if not canvas.get_rect().colliderect(r.inflate(200, 200)):
            return
        glow = 0.5 + 0.5 * math.sin(self.time * 5 + 1.5)
        rad = int(56 + 14 * glow)
        halo = pygame.Surface((rad * 2, rad * 2), pygame.SRCALPHA)
        pygame.draw.circle(halo, (*SELFIE_COLOR, int(50 + 60 * glow)), (rad, rad), rad)
        canvas.blit(halo, (r.centerx - rad, r.centery - rad))
        body = pygame.Rect(r.x, r.y + 12, r.w, r.h - 12)               # 機身＋上面的觀景窗凸起
        bump = pygame.Rect(r.x + 14, r.y + 2, 26, 16)
        for color, grow in ((OUTLINE, 5), (SELFIE_COLOR, 0)):
            pygame.draw.rect(canvas, color, bump.inflate(grow * 2, grow * 2), border_radius=4)
            pygame.draw.rect(canvas, color, body.inflate(grow * 2, grow * 2), border_radius=10)
        lens = (body.centerx, body.centery)
        pygame.draw.circle(canvas, OUTLINE, lens, 17)
        pygame.draw.circle(canvas, (255, 255, 255), lens, 12)
        pygame.draw.circle(canvas, OUTLINE, lens, 6)
        pygame.draw.circle(canvas, (255, 240, 120), (body.right - 11, body.y + 9), 4)   # 閃光燈

    def _to_screen(self, x, y):
        cx, cy = self._cam_px()
        return x * ZOOM - cx, y * ZOOM - cy

    def _panel(self, canvas, rect):
        panel = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(panel, PANEL_BG, panel.get_rect(), border_radius=14)
        pygame.draw.rect(panel, BORDER, panel.get_rect(), 3, border_radius=14)
        canvas.blit(panel, rect)

    def _draw_hud(self, canvas):
        # 館名
        for label, surf in self.label_surfs:
            sx, sy = self._to_screen(label["x"], label["y"])
            if -300 < sx < SCREEN_W + 300 and -60 < sy < SCREEN_H + 60:
                canvas.blit(surf, surf.get_rect(center=(sx, sy)))

        # 目標門口：上下跳動的箭頭；目標不在畫面內時，畫面邊緣顯示指向它的箭頭
        # 只有主要目的地（targets 的第一個）有箭頭；其他目的地可以進，但不一直指著它
        if self.time >= self.arrow_delay.get(self.target, 0):
            self._draw_target_arrow(canvas, self.m["doors"][self.target])

        # 任務（上方中央；左上角是音量鈕、劇情進度、回到標題）
        obj = self.fonts["obj"].render("目標：" + self.current_objective(), False, ACCENT)
        rect = obj.get_rect(midtop=(SCREEN_W // 2, 28)).inflate(56, 28)
        self._panel(canvas, rect)
        canvas.blit(obj, obj.get_rect(center=rect.center))
        total = self.hint_elapsed + self.time
        hint = next((h for sec, h in reversed(self.hints) if total >= sec), None)
        if hint:                                                  # 提示：任務欄下方常駐一行
            hs = self.fonts["prompt"].render("提示：" + hint, False, TEXT)
            hr = hs.get_rect(midtop=(SCREEN_W // 2, rect.bottom + 14)).inflate(44, 20)
            self._panel(canvas, hr)
            canvas.blit(hs, hs.get_rect(center=hr.center))

        # 門口提示／說的話
        now = pygame.time.get_ticks()
        text = None
        if self.say_text and now < self.say_until:
            text, color = self.say_text, TEXT
        elif self.near_piece is not None:
            text, color = FILM_PICK_TEXT, ACCENT
        elif self.near_nailong:
            text, color = NAILONG_PROMPT, ACCENT
        elif self.near and (self.near["name"] in self.targets      # 只有目的地（和綜四彩蛋）的門口才有提示
                            or self.near["name"] == SELFIE_DOOR):
            text, color = f"按 E 進入{self.near['name']}", ACCENT
        if text:
            surf = self.fonts["prompt"].render(text, False, color)
            rect = surf.get_rect(midbottom=(SCREEN_W // 2, SCREEN_H - 90)).inflate(60, 32)
            self._panel(canvas, rect)
            canvas.blit(surf, surf.get_rect(center=rect.center))

        if self.hint_surf is None:
            self.hint_surf = _outlined(self.fonts["hint"], HINT, TEXT, 2)
        canvas.blit(self.hint_surf, self.hint_surf.get_rect(bottomright=(SCREEN_W - 40, SCREEN_H - 26)))

        if self.film_button_shown():
            from scenes import film_puzzle as fp
            fp.draw_film_button(canvas, FILM_BUTTON, FILM_BUTTON.collidepoint(self.mouse), self.fonts["hint"])

    def film_button_shown(self):
        from scenes import film_puzzle as fp
        return self.film and fp.state["main"]

    def _draw_target_arrow(self, canvas, door):
        tx, ty = self._to_screen(door["x"], door["y"])
        bounce = math.sin(self.time * 6) * 10
        margin = 70
        if margin < tx < SCREEN_W - margin and margin + 60 < ty < SCREEN_H - margin:
            tip = (tx, ty - 110 + bounce)
            pygame.draw.polygon(canvas, OUTLINE, [(tip[0] - 26, tip[1] - 34), (tip[0] + 26, tip[1] - 34), (tip[0], tip[1] + 4)])
            pygame.draw.polygon(canvas, ACCENT, [(tip[0] - 18, tip[1] - 30), (tip[0] + 18, tip[1] - 30), (tip[0], tip[1] - 4)])
        else:
            hx, hy = self._to_screen(self.hero.x, self.hero.y - PLAYER_H / 2)
            ang = math.atan2(ty - hy, tx - hx)
            ex = max(margin, min(SCREEN_W - margin, SCREEN_W / 2 + math.cos(ang) * SCREEN_W))
            ey = max(margin + 60, min(SCREEN_H - margin, SCREEN_H / 2 + math.sin(ang) * SCREEN_W))
            pts = [(28, 0), (-18, -20), (-18, 20)]
            rot = [(ex + px * math.cos(ang) - py * math.sin(ang) + math.cos(ang) * bounce / 2,
                    ey + px * math.sin(ang) + py * math.cos(ang) + math.sin(ang) * bounce / 2) for px, py in pts]
            pygame.draw.polygon(canvas, OUTLINE, rot, 0)
            pygame.draw.polygon(canvas, ACCENT, rot, 6)


last_pos = None                   # 最近一次 walk_to 結束時矮為方的位置（地圖座標）
last_elapsed = 0.0                # 最近一次 walk_to 在大地圖上待了幾秒


def _run_pending(scene):
    """撿到碎片後要做的事（在地圖迴圈外播對話／開拼圖），做完回到地圖。"""
    from scenes import film_puzzle as fp
    from scenes.dialogue_scene import play_dialogue
    while scene.pending:
        item = scene.pending.pop(0)
        if item[0] == "dialogue":
            play_dialogue(item[1], events={"show_film": fp.show_acquired})
        elif item[0] == "puzzle" and fp.run_film_view():
            scene.entered, scene.done = FILM_SOLVED, True
        elif item[0] == "nailong":
            from scenes.rhythm_game import play_nailong_event
            play_nailong_event()
        elif item[0] == "selfie":
            from scenes.blackboard_photo import play_blackboard_photo
            play_blackboard_photo()
        music.play(BGM)
        pygame.key.stop_text_input()
        pygame.event.clear()


def walk_to(target, start=None, companions=False, objective=None, screen=None, film=False, arrow_delay=None,
            hints=None, hint_elapsed=0.0):
    """顯示校園地圖，直到玩家走到 target 門口並按 E。target / start 是 map.json doors 的 name。
    target 也可以是 list（多個目的地都能進，只有第一個有箭頭）：回傳玩家走進的那一個名稱。
    companions：巧巧和牛排在前面帶路（走向 list 的第一個）。objective：上方的任務文字（預設看 OBJECTIVES）。
    start 也可以是 (x, y) 地圖座標。film：底片碎片＋「底片」按鈕（在地圖上拼好底片時回傳 FILM_SOLVED）。
    arrow_delay：{目的地: 秒數}，過了這麼久才出現箭頭（float("inf") = 不出現）。
    hints：[(秒數, 提示)]，hint_elapsed + 這次待的時間到了就在任務欄下方顯示。"""
    if not pygame.get_init():
        pygame.init()
    screen = screen or pygame.display.get_surface()
    global last_pos, last_elapsed
    scene = CampusMap(target, start, companions, objective, film, arrow_delay, hints, hint_elapsed)
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    music.play(BGM)
    pygame.key.stop_text_input()    # 避免中文輸入法吃掉 WASD
    pygame.event.clear()
    pointer = None

    while not scene.done:
        dt = clock.tick(60) / 1000
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_e, pygame.K_SPACE, pygame.K_RETURN):
                if not (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT):
                    scene.try_enter()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos and scene.film_button_shown() and FILM_BUTTON.collidepoint(pos):
                    from scenes import film_puzzle as fp
                    sfx.play("paper")
                    if fp.run_film_view():
                        scene.entered, scene.done = FILM_SOLVED, True
                    music.play(BGM)
                    pygame.event.clear()
                    pointer = None
                elif pos and scene.piece_at_screen(pos) is not None:
                    scene.pick_piece()                    # 點靠近的碎片：撿起來，不走過去
                elif pos and scene.nailong_at_screen(pos):
                    scene.pending.append(("nailong",))
                elif pos and scene.selfie_at_screen(pos):
                    scene.pending.append(("selfie",))
                else:
                    pointer = pos
            elif event.type == pygame.MOUSEMOTION:
                scene.mouse = screen_to_virtual(event.pos, clamp=True)
                if pointer is not None:
                    pointer = scene.mouse
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                pointer = None
            elif event.type == pygame.WINDOWFOCUSLOST:
                pointer = None

        if scene.done:
            break
        run = bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
        scene.update(dt, pointer, run)
        if scene.pending:
            _run_pending(scene)
            pointer = None
            clock.tick()
            if scene.done:
                break
        scene.draw(canvas)
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()

    pygame.event.clear()
    last_pos = (scene.hero.x, scene.hero.y)
    last_elapsed = scene.time
    return scene.entered


if __name__ == "__main__":
    from scenes.dialogue_scene import init_display
    init_display("校園地圖測試")
    walk_to(sys.argv[1] if len(sys.argv) > 1 else "台達館", companions="--dogs" in sys.argv)
    pygame.quit()