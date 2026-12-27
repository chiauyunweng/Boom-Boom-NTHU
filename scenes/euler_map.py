"""上機考過關後的「舊紙地圖」解謎（一筆畫／Euler path）。

右側敘事：做炸彈的材料藏在地圖某處＋Euler 的故事（規則被墨水汙漬蓋住）。
下方「什麼是 Euler path？」按鈕：點了顯示規則，並解鎖成就「好好上離散」。
起點劉炯朗館有紅色標誌；每條路都走過且只走一次，最後停在成功湖（答案）。答對亮綠圈後直接接劇情。
    度數：劉炯朗館 3、成功湖 3，其餘都是雙數 → 一筆畫一定從一個單數點走到另一個單數點。

工具（右側四顆按鈕）：
    紅筆／藍筆   按住拖曳自由畫線（只能畫在地圖上）
    橡皮擦       劃過的那一筆整筆消失
    指出答案     地點圓點出現桃紅色外圈，點一個地點作答
記號存在 euler_marks.json（遊戲根目錄），解到一半關掉重開還在；答對、或重新開始遊戲時清空。

用法：
    from scenes.euler_map import run_euler_map
    run_euler_map()        # 答對才返回
"""
import math
import random
import sys

import pygame

import achievements
from scenes import settings, sfx
from scenes.i18n import tr
from scenes.dialogue_scene import (
    FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present, _wrap,
    get_virtual_screen, handle_window_event, screen_to_virtual,
)
from scenes.savegame import BASE_DIR, _read, _write

# ---------------- 敘事與提示 ----------------
# 右側的敘事：每個元素是一段；[[ ]] 裡的字會被墨水汙漬蓋住（玩家看不到，要按「什麼是 Euler path？」）
STORY = [
    "做炸彈的材料，就被藏在地圖上的某個地方……",
    "很久以前，數學家 Euler 在研究一座城市的橋時，發現了一種神奇的走法。只要[[每條路都只走一次]]，就能知道最後會停在哪裡。",
    "從紅色標誌出發，照著這種走法走到最後，就能找到你要的材料。",
]
START = "劉炯朗館"             # 紅色標誌標在這裡
ANSWER = "成功湖"
WRONG_TEXT = "{name}？不對，停在這裡的話，會有路沒走到。"
EULER_BTN_TEXT = "什麼是 Euler path？"          # 敘事下方的按鈕；點了顯示 EULER_INFO 並解鎖成就「好好上離散」
EULER_INFO = "每一條路都要走過，而且只能走一次。"
CORRECT_WAIT_MS = 800          # 答對：成功湖亮綠圈多久後直接接劇情（不顯示文字）

# ---------------- 地圖（地圖本身的座標，944 x 752） ----------------
MAP_W, MAP_H = 944, 752
PLACES = {
    "劉炯朗館": (180, 396), "台達館": (180, 206), "旺宏館": (480, 236), "化學館": (690, 118),
    "大草坪": (640, 300), "綜四": (846, 250), "小吃部": (372, 656), "成功湖": (660, 492),
}
# 地名放在圓點的哪一側：(方向, 間距)；方向用 pygame.Rect 的錨點名稱（地名的哪一點貼著圓點）
LABELS = {
    "劉炯朗館": ("midright", 18), "台達館": ("midbottom", 16), "旺宏館": ("topleft", 12),
    "化學館": ("midleft", 18), "大草坪": ("midright", 18), "綜四": ("midleft", 18),
    "小吃部": ("midtop", 16), "成功湖": ("topleft", 12),
}
# 英文地名比較長：另外指定位置，wrap=True 的拆成兩行（沒列出的沿用 LABELS）
LABELS_EN = {
    "劉炯朗館": ("midtop", 22, True),      # 圓點正下方置中，避開左上的紅色標誌
    "旺宏館": ("topleft", 12, True),       # 右下方兩行，不和綜四同高
    "綜四": ("midbottom", 18, True),       # 圓點正上方（這裡沒有路往上）
    "化學館": ("midbottom", 20, False),    # 圓點正上方，留點距離
    "大草坪": ("topright", 16, False),     # 左下方
}
LABEL_FONT_ZH, LABEL_FONT_EN = 30, 26      # 英文地名字小一點
LABEL_HALO = 3                             # 地名外圍描一圈紙色，壓到虛線時依然清楚
# 12 條路，不可增減。bend：弧度（正負代表往哪一側彎，相對於路長的比例）
ROADS = [
    ("劉炯朗館", "台達館", 0.10), ("劉炯朗館", "旺宏館", 0.06), ("劉炯朗館", "小吃部", 0.10),
    ("台達館", "旺宏館", -0.06), ("旺宏館", "化學館", -0.10), ("旺宏館", "小吃部", -0.06),
    ("化學館", "大草坪", -0.12), ("大草坪", "綜四", -0.10), ("大草坪", "小吃部", -0.06),
    ("大草坪", "成功湖", 0.12), ("綜四", "成功湖", -0.10), ("小吃部", "成功湖", 0.08),
]

# ---------------- 版面（1920x1080 虛擬畫布） ----------------
# 地圖紙圖檔（assets/obj/）：四周透明，內框（地圖座標 0~944 x 0~752 對應的範圍）在原圖的 PAPER_INNER
PAPER_IMG = "obj_euler_map.png"
PAPER_SIZE = (1101, 896)                       # 原圖大小
PAPER_INNER = pygame.Rect(98, 91, 904, 716)    # 原圖上內框的位置
PAPER_SCALE = MAP_W / PAPER_INNER.width
PAPER_POS = (30, 132)                          # 縮放後的紙放在畫面哪裡（左上角）
MAP_POS = (PAPER_POS[0] + round(PAPER_INNER.x * PAPER_SCALE), PAPER_POS[1] + round(PAPER_INNER.y * PAPER_SCALE))
MAP_RECT = pygame.Rect(MAP_POS, (MAP_W, MAP_H))

# 工具列在畫面最上面（左上角留給音量／劇情分支／回到標題按鈕）
TOOLS = [("red", "紅筆"), ("blue", "藍筆"), ("eraser", "橡皮擦"), ("answer", "指出答案")]
BTN_W, BTN_H, BTN_GAP = 280, 84, 24
_BAR_X = (SCREEN_W - (len(TOOLS) * BTN_W + (len(TOOLS) - 1) * BTN_GAP)) // 2
TOOL_RECTS = {key: pygame.Rect(_BAR_X + i * (BTN_W + BTN_GAP), 24, BTN_W, BTN_H) for i, (key, _) in enumerate(TOOLS)}

# 右側：題目、回應
SIDE_X = MAP_RECT.right + 140
SIDE_W = SCREEN_W - 30 - SIDE_X
STORY_RECT = pygame.Rect(SIDE_X, MAP_RECT.y - 40, SIDE_W, 440)
EULER_BTN = pygame.Rect(SIDE_X, STORY_RECT.bottom + 24, SIDE_W, 84)
REPLY_RECT = pygame.Rect(SIDE_X, EULER_BTN.bottom + 24, SIDE_W, MAP_RECT.bottom - EULER_BTN.bottom - 24)

# ---------------- 顏色 ----------------
PAPER = (236, 220, 178)
PAPER_EDGE = (196, 168, 118)
FRAME = (78, 48, 26)
ROAD = (98, 62, 32)
INK = (35, 26, 20)
PEN = {"red": (205, 40, 40), "blue": (40, 80, 200)}
PINK = (236, 48, 140)          # 桃紅色：指出答案時的外圈
OK_GREEN = (40, 150, 70)
TEXT = (255, 255, 255)
GOLD = (255, 230, 150)

PEN_W = 6
ERASER_R = 18
DOT_R = 11
PICK_R = 38                    # 指出答案時，點在圓點多近算點到
MARKS_PATH = BASE_DIR / "euler_marks.json"


def _quit():
    pygame.quit()
    sys.exit()


# ---------------- 道路幾何 ----------------
def road_points(a, b, bend, steps=48):
    """兩地之間略帶弧度的路（二次貝茲曲線），回傳地圖座標的點列。"""
    (x0, y0), (x2, y2) = PLACES[a], PLACES[b]
    dx, dy = x2 - x0, y2 - y0
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    cx = (x0 + x2) / 2 + nx * bend * length
    cy = (y0 + y2) / 2 + ny * bend * length
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        pts.append((u * u * x0 + 2 * u * t * cx + t * t * x2, u * u * y0 + 2 * u * t * cy + t * t * y2))
    return pts


def _dashed(surf, pts, color, width, dash=16, gap=11):
    """沿著點列畫虛線。"""
    on, left = True, dash
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while seg - pos > 1e-6:
            step = min(left, seg - pos)
            if on:
                t0, t1 = pos / seg, (pos + step) / seg
                pygame.draw.line(surf, color, (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0),
                                 (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1), width)
            pos += step
            left -= step
            if left <= 1e-6:
                on = not on
                left = dash if on else gap


def _label_layout(name):
    """(方向, 間距, 是否拆兩行)，依目前語言。"""
    if settings.is_en() and name in LABELS_EN:
        return LABELS_EN[name]
    return (*LABELS[name], False)


def label_lines(name, font):
    """地名要畫成哪幾行（已翻譯）。拆兩行時挑兩行寬度最接近的斷點。"""
    text = tr(name)
    words = text.split()
    if not _label_layout(name)[2] or len(words) < 2:
        return [text]
    cuts = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return list(min(cuts, key=lambda c: max(font.size(c[0])[0], font.size(c[1])[0])))


def label_surface(name, font):
    """地名（可兩行、置中對齊），外圍描一圈紙色。"""
    lines = label_lines(name, font)
    pad = LABEL_HALO
    w = max(font.size(ln)[0] for ln in lines) + pad * 2
    lh = font.get_linesize()
    surf = pygame.Surface((w, lh * len(lines) + pad * 2), pygame.SRCALPHA)
    for i, ln in enumerate(lines):
        ink = font.render(ln, FONT_ANTIALIAS, INK)
        halo = font.render(ln, FONT_ANTIALIAS, PAPER)
        x, y = (w - ink.get_width()) // 2, pad + i * lh
        for dx in range(-pad, pad + 1):
            for dy in range(-pad, pad + 1):
                if dx * dx + dy * dy <= pad * pad:
                    surf.blit(halo, (x + dx, y + dy))
        surf.blit(ink, (x, y))
    return surf


def label_rect(name, font, size=None):
    anchor, gap, _ = _label_layout(name)
    x, y = PLACES[name]
    w, h = size or label_surface(name, font).get_size()
    r = pygame.Rect(0, 0, w, h)
    offset = {
        "midright": (-gap, 0), "midleft": (gap, 0), "midbottom": (0, -gap), "midtop": (0, gap),
        "bottomright": (-gap, -gap), "topleft": (gap, gap), "bottomleft": (gap, -gap), "topright": (-gap, gap),
    }[anchor]
    setattr(r, anchor, (x + offset[0], y + offset[1]))
    r.clamp_ip(pygame.Rect(16, 16, MAP_W - 32, MAP_H - 32))    # 不要超出地圖紙內框
    return r


# ---------------- 靜態圖層 ----------------
def _wood_table():
    rnd = random.Random(7)
    bg = pygame.Surface((SCREEN_W, SCREEN_H))
    plank_h = 135
    for i, top in enumerate(range(0, SCREEN_H, plank_h)):
        base = [(118, 78, 46), (126, 84, 50), (110, 72, 42), (122, 80, 47)][i % 4]
        pygame.draw.rect(bg, base, (0, top, SCREEN_W, plank_h))
        for _ in range(16):                               # 木紋
            y = top + rnd.randint(6, plank_h - 6)
            amp, freq, ph = rnd.uniform(2, 6), rnd.uniform(0.004, 0.01), rnd.uniform(0, 6.28)
            shade = rnd.randint(-22, 14)
            col = tuple(max(0, min(255, c + shade)) for c in base)
            pts = [(x, y + amp * math.sin(x * freq + ph)) for x in range(0, SCREEN_W + 40, 40)]
            pygame.draw.lines(bg, col, False, pts, rnd.choice((1, 2)))
        pygame.draw.line(bg, (70, 44, 24), (0, top), (SCREEN_W, top), 4)          # 木板接縫
    return bg


def _paper_image():
    """載入地圖紙圖檔並縮放；找不到回傳 None（改用程式畫的紙）。"""
    from scenes.dialogue_scene import ASSET_DIR
    try:
        img = pygame.image.load(str(ASSET_DIR / "obj" / PAPER_IMG)).convert_alpha()
    except (FileNotFoundError, pygame.error):
        print(f"[euler_map] 找不到地圖紙：{PAPER_IMG}（使用程式畫的紙）")
        return None
    return pygame.transform.smoothscale(
        img, (round(img.get_width() * PAPER_SCALE), round(img.get_height() * PAPER_SCALE)))


PIN_SCALE_H = 60               # 起點紅色標誌的高度（地圖座標）


def _start_pin():
    from scenes.campus_map import _pin_sprite
    pin = _pin_sprite()
    w = round(pin.get_width() * PIN_SCALE_H / pin.get_height())
    return pygame.transform.smoothscale(pin, (w, PIN_SCALE_H))


def _map_layer(font, size=(MAP_W, MAP_H)):
    """道路、圓點、地名、起點紅色標誌（透明底），疊在紙上。"""
    layer = pygame.Surface(size, pygame.SRCALPHA)
    for a, b, bend in ROADS:
        _dashed(layer, road_points(a, b, bend), ROAD, 4)
    for name, (x, y) in PLACES.items():
        pygame.draw.circle(layer, INK, (x, y), DOT_R)
    for name in PLACES:                                   # 地名畫在所有圓點之後，描邊才蓋得住路線
        surf = label_surface(name, font)
        layer.blit(surf, label_rect(name, font, surf.get_size()))
    pin = _start_pin()                                    # 尖端插在起點圓點上
    x, y = PLACES[START]
    layer.blit(pin, pin.get_rect(midbottom=(x, y + 2)))
    return layer


def _paper(font):
    """沒有圖檔時用程式畫的紙。"""
    rnd = random.Random(3)
    paper = pygame.Surface((MAP_W, MAP_H))
    paper.fill(PAPER)
    for _ in range(2600):                                 # 紙張斑點
        x, y = rnd.randrange(MAP_W), rnd.randrange(MAP_H)
        d = rnd.randint(-14, 8)
        paper.set_at((x, y), tuple(max(0, min(255, c + d)) for c in PAPER))
    edge = pygame.Surface((MAP_W, MAP_H), pygame.SRCALPHA)   # 邊緣泛黃
    for i in range(36):
        a = int(70 * (1 - i / 36) ** 2)
        pygame.draw.rect(edge, (*PAPER_EDGE, a), (i, i, MAP_W - 2 * i, MAP_H - 2 * i), 1)
    paper.blit(edge, (0, 0))
    crease = pygame.Surface((MAP_W, MAP_H), pygame.SRCALPHA)  # 淡淡的摺痕（對折再三折）
    for x in (MAP_W // 3, MAP_W * 2 // 3):
        pygame.draw.line(crease, (120, 95, 60, 40), (x, 0), (x, MAP_H), 2)
        pygame.draw.line(crease, (255, 250, 230, 50), (x + 2, 0), (x + 2, MAP_H), 2)
    pygame.draw.line(crease, (120, 95, 60, 40), (0, MAP_H // 2), (MAP_W, MAP_H // 2), 2)
    pygame.draw.line(crease, (255, 250, 230, 50), (0, MAP_H // 2 + 2), (MAP_W, MAP_H // 2 + 2), 2)
    paper.blit(crease, (0, 0))
    paper.blit(_map_layer(font), (0, 0))
    pygame.draw.rect(paper, FRAME, paper.get_rect(), 10)                 # 深褐色外框
    pygame.draw.rect(paper, (120, 84, 50), paper.get_rect().inflate(-26, -26), 2)
    return paper


_NO_LINE_START = "，。、？！：；」』）…"


def _story_lines(para, font, max_w):
    """把一段敘事切成多行；每行是 [(文字, 是否被汙漬蓋住), ...]。標點不放行首。
    英文模式先翻譯，再以單字（連同後面的空白）為單位換行。"""
    from scenes.i18n import CJK, tr
    para = tr(para)
    english = not CJK.search(para)
    chars, hidden = [], False
    i = 0
    while i < len(para):
        if para.startswith("[[", i):
            hidden, i = True, i + 2
        elif para.startswith("]]", i):
            hidden, i = False, i + 2
        else:
            chars.append((para[i], hidden))
            i += 1
    if english:                                           # 字母併成單字：(單字含尾端空白, 是否蓋住)
        words = []
        for ch, h in chars:
            if words and words[-1][1] == h and not (words[-1][0].endswith(" ") and ch != " "):
                words[-1][0] += ch
            else:
                words.append([ch, h])
        chars = [(w, h) for w, h in words]
    lines, cur = [], []
    for ch, h in chars:
        text = "".join(c for c, _ in cur) + ch
        if cur and font.size(text)[0] > max_w and ch not in _NO_LINE_START:
            lines.append(cur)
            cur = []
        cur.append((ch, h))
    if cur:
        lines.append(cur)
    out = []
    for line in lines:                                    # 連續同狀態的字合成一段
        runs = []
        for ch, h in line:
            if runs and runs[-1][1] == h:
                runs[-1][0] += ch
            else:
                runs.append([ch, h])
        out.append([(t, h) for t, h in runs])
    return out


def _ink_blot(w, h, seed):
    """蓋住文字的墨水汙漬（不規則的深色團塊＋飛濺小點）。"""
    rnd = random.Random(seed)
    pad = 16
    surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    ink = (38, 30, 40)
    cy = pad + h // 2
    r_min, r_max = int(h * 0.36), int(h * 0.5)
    pygame.draw.rect(surf, (*ink, 235), (pad + r_min, cy - r_min, max(1, w - 2 * r_min), 2 * r_min))
    x = pad + r_min
    while x <= pad + w - r_min:                           # 沿著文字鋪一串大小不一的圓，邊緣才不規則
        r = rnd.randint(r_min, r_max)
        pygame.draw.circle(surf, (*ink, 235), (x, cy + rnd.randint(-3, 3)), r)
        x += rnd.randint(r // 2, r)
    for _ in range(7):                                    # 上下的飛濺點（不超出文字行太多）
        px = rnd.randint(pad, pad + w)
        py = cy + rnd.choice((-1, 1)) * rnd.randint(r_max + 3, r_max + 9)
        pygame.draw.circle(surf, (*ink, 200), (px, py), rnd.randint(2, 3))
    return surf, pad


def _wrap_text(text, font, max_w):
    """逐字換行，但標點不放在行首（往上一行塞）。"""
    lines = _wrap(text, font, max_w)
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in _NO_LINE_START:
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:]
    return [ln for ln in lines if ln]


def _panel(target, rect, fill, border, width=4, radius=16):
    s = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(s, fill, s.get_rect(), border_radius=radius)
    pygame.draw.rect(s, border, s.get_rect(), width, border_radius=radius)
    target.blit(s, rect)


# ---------------- 記號存檔 ----------------
def load_marks():
    data = _read(MARKS_PATH) or {}
    strokes = []
    for s in data.get("strokes", []):
        try:
            if s["color"] in PEN and len(s["points"]) >= 1:
                strokes.append({"color": s["color"], "points": [(float(x), float(y)) for x, y in s["points"]]})
        except (KeyError, TypeError, ValueError):
            continue
    return strokes
    
def load_tried():
        data = _read(MARKS_PATH) or {}
        return {name for name in data.get("tried", []) if name in PLACES and name != ANSWER}


def clear_marks():
    """清掉畫過的記號（答對時、重新開始遊戲時）。"""
    try:
        MARKS_PATH.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        print(f"[euler_map] 清除記號失敗：{e}")


def save_marks(strokes, tried):
    _write(MARKS_PATH, {
        "strokes": [{"color": s["color"], "points": [[round(x, 1), round(y, 1)] for x, y in s["points"]]}
                    for s in strokes],
        "tried": sorted(tried),
    })


def _seg_dist(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _hits(stroke, p, r):
    pts = stroke["points"]
    if len(pts) == 1:
        return math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) <= r
    return any(_seg_dist(p, a, b) <= r for a, b in zip(pts, pts[1:]))


def _draw_stroke(surf, stroke, ox=0, oy=0):
    color = PEN[stroke["color"]]
    pts = [(x + ox, y + oy) for x, y in stroke["points"]]
    if len(pts) > 1:
        pygame.draw.lines(surf, color, False, pts, PEN_W)
    for p in pts:                                         # 圓頭，轉彎才不會有缺口
        pygame.draw.circle(surf, color, p, PEN_W // 2)


# ---------------- 主迴圈 ----------------
def run_euler_map():
    """舊紙地圖解謎；答對（點成功湖）後返回。"""
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    label_font = _make_font(LABEL_FONT_EN if settings.is_en() else LABEL_FONT_ZH)
    story_font = _make_font(36)
    btn_font = _make_font(40)
    reply_font = _make_font(36)
    table = _wood_table()
    paper_img = _paper_image()
    if paper_img is not None:                       # 圖檔紙：影子照紙的形狀
        layer = _map_layer(label_font)
        shadow = pygame.mask.from_surface(paper_img).to_surface(
            setcolor=(0, 0, 0, 90), unsetcolor=(0, 0, 0, 0))
        paper, paper_pos = paper_img, PAPER_POS
    else:
        layer = None
        shadow = pygame.Surface((MAP_W + 30, MAP_H + 30), pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 90), shadow.get_rect(), border_radius=12)
        paper, paper_pos = _paper(label_font), MAP_RECT.topleft

    strokes = load_marks()
    tried = load_tried()   
    tool = "red"
    drawing = None                 # 正在畫的那一筆
    erasing = False
    reply = ""
    reply_color = INK
    story = [_story_lines(p, story_font, STORY_RECT.width - 60) for p in STORY]
    blots = {}
    solved_at = None
    mouse = (0, 0)

    def to_map(pos):
        return (pos[0] - MAP_RECT.x, pos[1] - MAP_RECT.y)

    def erase_at(p):
        nonlocal strokes
        keep = [s for s in strokes if not _hits(s, p, ERASER_R)]
        if len(keep) != len(strokes):
            strokes = keep
            sfx.play("paper")
            save_marks(strokes, tried)

    def place_at(p):
        for name, (x, y) in PLACES.items():
            if math.hypot(p[0] - x, p[1] - y) <= PICK_R:
                return name
        return None

    pygame.key.stop_text_input()
    pygame.event.clear()
    while True:
        clock.tick(60)
        now = pygame.time.get_ticks()
        if solved_at is not None and now - solved_at >= CORRECT_WAIT_MS:
            return
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
                mp = to_map(mouse)
                if drawing is not None:
                    mp = (max(0, min(MAP_W, mp[0])), max(0, min(MAP_H, mp[1])))
                    last = drawing["points"][-1]
                    if math.hypot(mp[0] - last[0], mp[1] - last[1]) >= 3:
                        drawing["points"].append(mp)
                elif erasing:
                    erase_at(mp)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos is None:
                    continue
                mouse = pos
                if solved_at is not None:                 # 答對後點一下直接繼續
                    return
                if EULER_BTN.collidepoint(pos):
                    reply, reply_color = EULER_INFO, INK
                    sfx.play("paper")
                    achievements.unlock("discrete_math")      # 成就「好好上離散」
                    continue
                hit_tool = next((k for k, r in TOOL_RECTS.items() if r.collidepoint(pos)), None)
                if hit_tool:
                    tool = hit_tool
                    sfx.play("pickup")
                    continue
                if not MAP_RECT.collidepoint(pos):
                    continue
                mp = to_map(pos)
                if tool in PEN:
                    drawing = {"color": tool, "points": [mp]}
                elif tool == "eraser":
                    erasing = True
                    erase_at(mp)
                elif tool == "answer":
                    name = place_at(mp)
                    if name == ANSWER:
                        if tried >= set(PLACES) - {ANSWER}:    # 其他地點全都指過了
                            achievements.unlock("brute_force")
                        reply = ""                         # 答對不顯示文字，亮一下綠圈就接劇情
                        solved_at = now
                        clear_marks()                      # 解開了：下次（重玩）是乾淨的地圖
                        sfx.play("catch")
                    elif name is not None:
                        if name not in tried:
                            tried.add(name)
                            save_marks(strokes, tried)
                        reply = WRONG_TEXT.format(name=name)
                        reply_color = (170, 30, 30)
                        sfx.play("paper")
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if drawing is not None:
                    strokes.append(drawing)
                    drawing = None
                    save_marks(strokes, tried)
                erasing = False
            elif event.type == pygame.KEYDOWN and solved_at is not None and event.key in (
                    pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE):
                return

        # ---- 畫面 ----
        canvas.blit(table, (0, 0))
        canvas.blit(shadow, (paper_pos[0] - 6, paper_pos[1] + 6))
        canvas.blit(paper, paper_pos)
        if layer is not None:
            canvas.blit(layer, MAP_RECT)
        canvas.set_clip(MAP_RECT.inflate(-8, -8))
        for s in strokes + ([drawing] if drawing else []):
            _draw_stroke(canvas, s, *MAP_RECT.topleft)
        canvas.set_clip(None)

        mp = to_map(mouse)
        if tool == "answer" and solved_at is None:
            hover = place_at(mp)
            for name, (x, y) in PLACES.items():
                r = DOT_R + (14 if name == hover else 9)
                pygame.draw.circle(canvas, PINK, (MAP_RECT.x + x, MAP_RECT.y + y), r, 5)
        if solved_at is not None:
            x, y = PLACES[ANSWER]
            pygame.draw.circle(canvas, OK_GREEN, (MAP_RECT.x + x, MAP_RECT.y + y), DOT_R + 16, 6)

        # 敘事（[[ ]] 的部分被墨水汙漬蓋住）
        _panel(canvas, STORY_RECT, (*PAPER, 245), FRAME, 5, 14)
        y = STORY_RECT.y + 28
        for pi, para in enumerate(story):
            for li, line in enumerate(para):
                x = STORY_RECT.x + 30
                for ri, (text, hidden) in enumerate(line):
                    w = story_font.size(text)[0]
                    if hidden:
                        key = (pi, li, ri)
                        if key not in blots:
                            blots[key] = _ink_blot(w, story_font.get_height(), hash(key) & 0xffff)
                        blot, pad = blots[key]
                        canvas.blit(blot, (x - pad, y - pad))
                    else:
                        canvas.blit(story_font.render(text, FONT_ANTIALIAS, INK), (x, y))
                    x += w
                y += story_font.get_linesize() + 6
            y += 16

        # 工具按鈕
        for key, label in TOOLS:
            r = TOOL_RECTS[key]
            sel = key == tool
            hov = r.collidepoint(mouse)
            fill = (95, 60, 34, 245) if sel else ((70, 46, 28, 235) if hov else (48, 32, 20, 225))
            _panel(canvas, r, fill, GOLD if sel else (170, 130, 90), 5 if sel else 3, 14)
            icon_c = (r.x + 50, r.centery)
            if key in PEN:
                pygame.draw.circle(canvas, PEN[key], icon_c, 20)
                pygame.draw.circle(canvas, TEXT, icon_c, 20, 3)
            elif key == "eraser":
                er = pygame.Rect(0, 0, 40, 26)
                er.center = icon_c
                pygame.draw.rect(canvas, (240, 170, 180), er, border_radius=5)
                pygame.draw.rect(canvas, TEXT, er, 3, border_radius=5)
            else:
                pygame.draw.circle(canvas, PINK, icon_c, 20, 5)
                pygame.draw.circle(canvas, TEXT, icon_c, 7)
            t = btn_font.render(label, FONT_ANTIALIAS, GOLD if sel else TEXT)
            canvas.blit(t, t.get_rect(midleft=(r.x + 88, r.centery)))

        # 「什麼是 Euler path？」按鈕
        hov = EULER_BTN.collidepoint(mouse)
        _panel(canvas, EULER_BTN, (70, 46, 28, 235) if hov else (48, 32, 20, 225), GOLD if hov else (170, 130, 90), 3, 14)
        t = btn_font.render(EULER_BTN_TEXT, FONT_ANTIALIAS, GOLD if hov else TEXT)
        canvas.blit(t, t.get_rect(center=EULER_BTN.center))

        # 回應
        if reply:
            _panel(canvas, REPLY_RECT, (*PAPER, 245), FRAME, 5, 14)
            y = REPLY_RECT.y + 26
            for i, para in enumerate(reply.split("\n")):     # 第一段（對／錯）用顏色，提示用墨色
                for ln in _wrap_text(para, reply_font, REPLY_RECT.width - 60):
                    canvas.blit(reply_font.render(ln, FONT_ANTIALIAS, reply_color if i == 0 else INK),
                                (REPLY_RECT.x + 30, y))
                    y += reply_font.get_linesize() + 6
                y += 10

        # 游標提示
        if MAP_RECT.collidepoint(mouse) and solved_at is None:
            if tool in PEN:
                pygame.draw.circle(canvas, PEN[tool], mouse, PEN_W // 2 + 1)
            elif tool == "eraser":
                pygame.draw.circle(canvas, (60, 60, 60), mouse, ERASER_R, 2)

        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


if __name__ == "__main__":
    from scenes.dialogue_scene import init_display
    init_display("Euler Map Test")
    run_euler_map()
    pygame.quit()
