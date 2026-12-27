"""化學館關卡：把釣到的物品拖到棋盤上對應的剪影，再玩華容道把「氫化鋁鋰」推出出口。

流程（由 play_alchemy_chapter 串起）：
    alchemy_find_clue → alchemy_device（看說明書）→ 小遊戲（全程共用 3 分鐘倒數）
        第一階段：物品欄 → 拖到剪影上配對（放錯就彈回物品欄，不扣時間）
        第二階段：全部配對完成後棋盤解鎖，拖曳方塊滑動（規則在 scenes/klotski.py）
                  6x6 正方形棋盤（Unblock Me 風格）：橫的方塊只能左右滑、直的只能上下滑，
                  紅色的 2x1「氫化鋁鋰」往右推出右側第 3 列的出口就過關
                  盤面和每塊方塊的物品是「這一輪的計畫」（new_plan()：新的一輪開始釣魚前抽，跟著存檔走），
                  釣魚關卡照 required_items() 知道要釣哪些物品、各幾個；情書有 LETTER_CHANCE 的機率出現。
                  第一階段的剪影和第二階段的方塊是同一個 board；棋盤左邊的 Reset 會還原成這次抽到的初始盤面
                  （倒數照跑、已填裝的物品不用重放）
                  Reset 下面的「提示」按鈕：按一次就用箭頭提示一步最佳下一步（推了之後箭頭就收起來，要再按）：
                  klotski.Solver 在背景（每幀幾毫秒）算出每個盤面離出口幾步，玩家亂推也會跟著最新盤面更新
        氫化鋁鋰推出右側出口 → alchemy_succeed → ending_succeed
        時間到                → alchemy_failed
    物品欄只顯示手上還能放的數量（不寫出需要幾個）；不夠的話放完就沒了，這時棋盤左邊有「回成功湖釣魚」按鈕：
        走校園地圖到成功湖 → 補釣（物品可以重複釣到）→ 走回化學館 → 小遊戲重新開始（倒數重算）

用法：
    from scenes.alchemy_scene import play_alchemy_chapter, run_alchemy
    play_alchemy_chapter(caught_items)   # caught_items：釣魚關卡得到的物品名稱 list
"""
import math
import random
import sys
from collections import Counter

import pygame

import achievements
from scenes import music, settings, sfx
from scenes.campus_map import draw_map_button, map_button_rect
from scenes.klotski import COLS, DIRS, EXIT_ROW, LEVELS, ROWS, TARGET, Board, Solver, pick_level
from scenes.dialogue_scene import (
    ASSET_DIR, FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present, _wrap,
    get_virtual_screen, get_virtual_snapshot, handle_window_event, init_display,
    play_dialogue, screen_to_virtual,
)

# ---------------- 可調整設定 ----------------
TIME_LIMIT_SEC = 180          # 總時間 3 分鐘（配對 + 華容道）
TIMER_LABEL = "煉製炸彈"           # 計時器下方的小字

# 說明書內容
MANUAL_TITLE = "實驗裝置使用說明書"
MANUAL_TEXT = (
    "一、填裝材料\n"
    "將物品拖曳到裝置上形狀相符的剪影中。\n"
    "同一種材料可能需要填裝好幾格。\n"
    "\n"
    "二、取出核心\n"
    "全部填裝完成後，裝置會解除鎖定。\n"
    "拖曳方塊滑向空格，替「氫化鋁鋰」清出一條路，\n"
    "再把它從右側的出口推出去。\n"
    "橫的方塊只能左右移動，直的方塊只能上下移動。\n"
    "\n"
    "※ 裝置啟動後限時三分鐘，逾時將通報駐警隊。"
)
MANUAL_RECT = pygame.Rect(0, 0, 1100, 720)
MANUAL_RECT.center = (SCREEN_W // 2, SCREEN_H // 2)    # 最小尺寸；內文較長（英文）時往下長高
MANUAL_HINT_GAP = 60           # 內文最後一行和底部「點擊關閉」提示之間至少留多少
PAPER_COLOR = (245, 235, 210)
INK_COLOR = (60, 40, 30)
PAPER_EDGE_COLOR = (205, 185, 150)   # 說明書底部提示上方的分隔線

# 物品名稱 → assets/obj 底下的圖檔
ITEM_IMAGES = {
    "高姐姐的腳踏車": "obj_bicycle.PNG",
    "DYY的銅板": "obj_coin.PNG",
    "學生腐爛的夢想": "obj_garbage.PNG",
    "氫化鋁鋰": "obj_Li.PNG",
    "漁父的包包": "obj_fisherman_bag.PNG",
    "卡比獸的情書": "obj_love_letter.PNG",
}
ALL_ITEMS = list(ITEM_IMAGES)

# 棋盤方塊 → 物品（盤面是隨機抽的，所以看方向不看字母）：目標是氫化鋁鋰；
# 其他橫的方塊由左上到右下輪流配 HORIZONTAL_ITEMS，直的輪流配 VERTICAL_ITEMS（每一輪的順序隨機）。
# 情書（橫長的圖）有 LETTER_CHANCE 的機率加入橫的物品池，加入時至少會出現一塊。
TARGET_ITEM = "氫化鋁鋰"                                    # 2x1 紅色目標
HORIZONTAL_ITEMS = ["高姐姐的腳踏車", "DYY的銅板"]
VERTICAL_ITEMS = ["學生腐爛的夢想", "漁父的包包"]
LETTER_ITEM = "卡比獸的情書"
LETTER_CHANCE = 0.6

# 華容道提示：按「提示」按鈕才顯示一步（盤面一變就收起來）
HINT_COLOR_ARROW = (255, 225, 90)
SOLVER_BUDGET_MS = 3                                       # 求解器每幀最多算幾毫秒

BG_NAME = "bg_dlg_go_alchemy.png"

SLOT_SIZE = 150               # 上方物品欄每格大小
SLOT_GAP = 30
SLOT_TOP = 40
ICON_PAD = 14                 # 圖示與格子邊緣的距離
DRAG_SIZE = 150               # 拖曳中的物品顯示大小

CELL = 120                    # 棋盤每格大小（6x6 → 720x720 正方形）
FRAME_W = 20                  # 木框粗細
BOARD_RECT = pygame.Rect(0, 244, COLS * CELL, ROWS * CELL)
BOARD_RECT.centerx = SCREEN_W // 2
EXIT_RECT = pygame.Rect(BOARD_RECT.right, BOARD_RECT.top + EXIT_ROW * CELL, FRAME_W, CELL)   # 右側第 3 列的缺口
BLOCK_GAP = 4                 # 方塊四周的縫隙
BLOCK_PAD = 12                # 圖示與方塊邊緣的距離
CLICK_SLOP = 10               # 按下到放開移動不到這個距離就算「點擊」
UNLOCK_TOAST = "填裝完成，裝置已解鎖！"
UNLOCK_TOAST_MS = 2200
SUCCESS_MS = 1500             # 推出出口後停留多久

MANUAL_ICON_RECT = pygame.Rect(0, 0, 150, 190)    # 棋盤右側可點擊的說明書
MANUAL_ICON_RECT.midleft = (BOARD_RECT.right + 130, BOARD_RECT.centery)
FISH_RECT = pygame.Rect(0, 0, 300, 150)           # 棋盤左側「回成功湖釣魚」（缺材料時才出現）
FISH_RECT.midright = (BOARD_RECT.left - 90, BOARD_RECT.centery)
FISH_LABEL = ("材料不夠？", "回成功湖釣魚")
MISSING_TOAST = "材料不夠！回成功湖再釣一些吧"
RESET_RECT = pygame.Rect(0, 0, 240, 100)          # 棋盤左側「Reset」（第二階段才出現，跟釣魚按鈕同一位置）
RESET_RECT.midright = FISH_RECT.midright
RESET_LABEL = ("Reset", "盤面重來")
HINT_RECT = RESET_RECT.move(0, RESET_RECT.h + 30)  # Reset 下面「提示」（第二階段才出現）
HINT_LABEL = ("提示", "下一步怎麼推")
# 彩蛋：華容道最後 TA_PEEK_SEC 秒，小助教沿著畫面左右邊緣（或左下角）慢慢走一小段、停一下、淡出，
# 隔 TA_GAP_MS 再換一條路線出現，一直重複到被點到或時間到。路線都避開棋盤、Reset／提示、說明書、物品欄、倒數與大地圖鈕。
# 點到他：倒數暫停 → 成就「你太菜了」→ 對話（alchemy_ta_mercy.json）→ 照 BFS 最短解自動把盤面推完 → 過關
TA_PEEK_SEC = 30
TA_SIZE = 80
TA_FADE_MS = 350              # 出現／消失的淡入淡出
TA_SPEED = 110                # 走路速度（px/秒）
TA_PAUSE_MS = 700             # 走到終點後停一下
TA_GAP_MS = 5000              # 退場（淡出完）後隔多久再從邊緣登場
_TA_L, _TA_R = 30, SCREEN_W - 30 - TA_SIZE
TA_ROUTES = [                 # (起點, 終點) 左上角座標；每次隨機挑一條、隨機決定順向或反向
    ((_TA_L, 250), (_TA_L, 560)),                 # 左側上段
    ((_TA_L, 900), (_TA_L, 600)),                 # 左側下段
    ((_TA_R, 300), (_TA_R, 580)),                 # 右側上段（倒數下方）
    ((_TA_R, 840), (_TA_R, 600)),                 # 右側下段（大地圖鈕上方）
    ((40, SCREEN_H - 20 - TA_SIZE), (260, SCREEN_H - 20 - TA_SIZE)),   # 左下角沿底邊
]
AUTO_STEP_MS = 200            # 助教自動解：每推一格的間隔
AUTO_START_MS = 400           # 對話結束後先停一下再開始推
TA_MERCY_TEXT = "助教幫你解完了！"
MAP_RECT = map_button_rect("bottomright")   # 右下角紅色圖釘按鈕「大地圖」（右上角是倒數）

TEXT_COLOR = (255, 255, 255)
HINT_COLOR = (220, 220, 220)
WARN_COLOR = (255, 90, 90)
SLOT_COLOR = (20, 20, 40, 170)
SLOT_BORDER = (180, 180, 255)
ACCENT = (255, 230, 150)
SILHOUETTE_COLOR = (22, 20, 32, 255)
FRAME_COLOR = (112, 70, 38)
FRAME_EDGE = (62, 36, 18)
BOARD_COLOR = (38, 26, 20)
LOCKED_FILL, LOCKED_EDGE = (118, 112, 116), (74, 68, 76)        # 還沒配對（剪影）
BLOCK_FILL, BLOCK_EDGE = (240, 224, 186), (150, 108, 62)        # 已配對
TARGET_FILL, TARGET_EDGE = (226, 72, 60), (130, 24, 18)         # 氫化鋁鋰（紅色目標）
# --------------------------------------------


def _quit():
    pygame.quit()
    sys.exit()


def _load_item(name):
    """載入物品原圖並裁掉透明邊。"""
    path = ASSET_DIR / "obj" / ITEM_IMAGES[name]
    try:
        img = pygame.image.load(str(path)).convert_alpha()
    except (FileNotFoundError, pygame.error):
        print(f"[alchemy_scene] 找不到素材：{path}")
        img = pygame.Surface((64, 64), pygame.SRCALPHA)
        img.fill((200, 80, 200))
        return img
    return img.subsurface(img.get_bounding_rect(min_alpha=1)).copy()


def _fit(img, w, h):
    """等比縮放到 w x h 以內。"""
    scale = min(w / img.get_width(), h / img.get_height())
    return pygame.transform.smoothscale(
        img, (max(1, int(img.get_width() * scale)), max(1, int(img.get_height() * scale))))


def _silhouette(icon):
    """把圖示變成單色剪影（半透明的地方也算在內）。"""
    return pygame.mask.from_surface(icon, 40).to_surface(
        setcolor=SILHOUETTE_COLOR, unsetcolor=(0, 0, 0, 0))


def _load_bg():
    try:
        bg = pygame.image.load(str(ASSET_DIR / "bg" / BG_NAME)).convert()
    except (FileNotFoundError, pygame.error):
        bg = pygame.Surface((SCREEN_W, SCREEN_H))
        bg.fill((15, 15, 25))
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))                   # 背景壓暗，讓物品與裝置更明顯
    bg.blit(shade, (0, 0))
    return bg


def _panel(target, rect, fill, border, width=4, radius=18):
    surf = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(surf, fill, surf.get_rect(), border_radius=radius)
    target.blit(surf, rect.topleft)
    pygame.draw.rect(target, border, rect, width, border_radius=radius)


class _WalkingTA:
    """沿畫面邊緣散步的小助教：淡入 → 走一小段 → 停一下 → 淡出 → 隔 TA_GAP_MS → 換一條路線再來。"""

    def __init__(self, rng=random):
        self.rng = rng
        self.route = None
        self._next()

    def _next(self):
        choices = [r for r in TA_ROUTES if r is not self.route] or TA_ROUTES
        self.route = self.rng.choice(choices)
        self.a, self.b = self.route if self.rng.random() < 0.5 else self.route[::-1]
        self.walk_ms = math.dist(self.a, self.b) / TA_SPEED * 1000
        self.total_ms = TA_FADE_MS + self.walk_ms + TA_PAUSE_MS + TA_FADE_MS
        self.t = 0.0

    def update(self, dt):
        self.t += dt
        if self.t >= self.total_ms + TA_GAP_MS:
            self._next()

    def visible(self):
        return self.t < self.total_ms              # 退場後的間隔期間不畫、也點不到

    def alpha(self):
        if not self.visible():
            return 0.0
        return max(0.0, min(1.0, self.t / TA_FADE_MS, (self.total_ms - self.t) / TA_FADE_MS))

    def walking(self):
        return TA_FADE_MS <= self.t < TA_FADE_MS + self.walk_ms

    def rect(self):
        k = max(0.0, min(1.0, (self.t - TA_FADE_MS) / self.walk_ms))
        x = self.a[0] + (self.b[0] - self.a[0]) * k
        y = self.a[1] + (self.b[1] - self.a[1]) * k
        if self.walking():                                   # 一蹦一蹦的走路感
            y -= abs(math.sin(self.t / 150)) * 8
        # 點擊範圍 = 圖片實際大小，置中放在路線上那一格 TA_SIZE x TA_SIZE 裡
        w, h = _peek_ta_image().get_size()
        return pygame.Rect(round(x) + (TA_SIZE - w) // 2, round(y) + (TA_SIZE - h) // 2, w, h)

    def clickable(self):
        return self.alpha() > 0.3

    def draw(self, target, font, hover):
        if not self.visible():
            return
        r = self.rect()
        img = _peek_ta_image()
        if self.walking():                                   # 走路時左右搖擺
            img = pygame.transform.rotate(img, math.sin(self.t / 150) * 7)
        img.set_alpha(round(255 * self.alpha()))
        if hover:                                            # 滑過去：圖片後面一層淡淡的亮光＋「？」
            glow = pygame.Surface(r.inflate(16, 16).size, pygame.SRCALPHA)
            pygame.draw.rect(glow, (255, 230, 120, 90), glow.get_rect(), border_radius=14)
            target.blit(glow, glow.get_rect(center=r.center))
        target.blit(img, img.get_rect(center=r.center))
        if hover:
            q = font.render("？", FONT_ANTIALIAS, ACCENT)
            qr = (q.get_rect(midleft=(r.right + 6, r.top + 10)) if r.centerx < SCREEN_W // 2
                  else q.get_rect(midright=(r.left - 6, r.top + 10)))
            target.blit(q, qr)


_peek_cache = {}


def _peek_ta_image():
    """小助教：直接用上機考的助教立繪（裁掉四周透明邊、等比縮進 TA_SIZE x TA_SIZE，保留透明背景，不裁圓）。
    找不到素材時用一張寫著「助教」的小牌子代替。"""
    if "img" not in _peek_cache:
        from scenes.exam_scene import _ta_portrait      # 延後 import：exam_scene 也 import 本模組
        img = _ta_portrait((TA_SIZE, TA_SIZE))
        if img is None:
            img = pygame.Surface((TA_SIZE, TA_SIZE), pygame.SRCALPHA)
            pygame.draw.rect(img, (240, 200, 160), img.get_rect(), border_radius=12)
            lab = _make_font(24).render("助教", FONT_ANTIALIAS, (40, 30, 20))
            img.blit(lab, lab.get_rect(center=img.get_rect().center))
        _peek_cache["img"] = img
    return _peek_cache["img"]


def _draw_timer(target, big_font, small_font, remaining_ms):
    """右上角倒數：黑底框 + 下方小字標籤，最後 10 秒變紅（與上機考相同）。"""
    secs = max(0, (remaining_ms + 999) // 1000)
    color = WARN_COLOR if secs <= 10 else TEXT_COLOR
    t = big_font.render(f"{secs // 60:02d}:{secs % 60:02d}", FONT_ANTIALIAS, color)
    r = t.get_rect(topright=(SCREEN_W - 50, 40))
    _panel(target, r.inflate(40, 20), (0, 0, 0, 150), (180, 180, 255), 3, 12)
    target.blit(t, r)
    lab = small_font.render(TIMER_LABEL, FONT_ANTIALIAS, HINT_COLOR)
    target.blit(lab, lab.get_rect(topright=(r.right, r.bottom + 22)))


def _draw_manual_icon(target, font, hover):
    r = MANUAL_ICON_RECT
    fold = 36
    pts = [r.topleft, (r.right - fold, r.top), (r.right, r.top + fold), r.bottomright, r.bottomleft]
    pygame.draw.polygon(target, PAPER_COLOR, pts)
    pygame.draw.polygon(target, (200, 185, 150),
                        [(r.right - fold, r.top), (r.right - fold, r.top + fold), (r.right, r.top + fold)])
    pygame.draw.polygon(target, ACCENT if hover else INK_COLOR, pts, 5 if hover else 3)
    for k in range(5):
        y = r.top + 60 + k * 24
        pygame.draw.line(target, (150, 130, 100), (r.left + 20, y), (r.right - 20 - (k % 2) * 30, y), 3)
    label = font.render("說明書", FONT_ANTIALIAS, ACCENT if hover else TEXT_COLOR)
    target.blit(label, label.get_rect(midtop=(r.centerx, r.bottom + 12)))


def _draw_manual(target, title_font, font):
    """在畫面中央畫出攤開的說明書（含半透明遮罩）。"""
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 170))
    target.blit(shade, (0, 0))
    # 先排好內文，再依內文長度決定說明書高度：關閉提示固定在內文下方、紙張最底部的留白（中英文都不會疊到）
    lines = _wrap(MANUAL_TEXT, font, MANUAL_RECT.width - 160)
    hint = font.render("點擊任意處或按空白鍵關閉", FONT_ANTIALIAS, (130, 110, 90))
    step = font.get_linesize() + 14
    def height(step):
        return 165 + len(lines) * step + MANUAL_HINT_GAP + hint.get_height() + 36
    while height(step) > SCREEN_H - 40 and step > font.get_linesize():
        step -= 2                                         # 太長就先縮行距
    r = MANUAL_RECT.copy()
    r.height = max(MANUAL_RECT.height, height(step))
    r.center = (SCREEN_W // 2, SCREEN_H // 2)
    pygame.draw.rect(target, PAPER_COLOR, r, border_radius=12)
    pygame.draw.rect(target, INK_COLOR, r, 6, border_radius=12)

    title = title_font.render(MANUAL_TITLE, FONT_ANTIALIAS, INK_COLOR)
    target.blit(title, title.get_rect(midtop=(r.centerx, r.top + 50)))
    pygame.draw.line(target, INK_COLOR, (r.left + 80, r.top + 125), (r.right - 80, r.top + 125), 3)

    y = r.top + 165
    for ln in lines:
        if ln:
            target.blit(font.render(ln, FONT_ANTIALIAS, INK_COLOR), (r.left + 80, y))
        y += step

    pygame.draw.line(target, PAPER_EDGE_COLOR, (r.left + 80, r.bottom - hint.get_height() - 58),
                     (r.right - 80, r.bottom - hint.get_height() - 58), 2)
    target.blit(hint, hint.get_rect(midbottom=(r.centerx, r.bottom - 30)))


def _is_close_event(event):
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        return screen_to_virtual(event.pos) is not None
    return (
        (event.type == pygame.KEYDOWN
            and event.key in (pygame.K_SPACE, pygame.K_ESCAPE, pygame.K_RETURN))
        or (event.type == pygame.TEXTINPUT and event.text == " ")
    )


def show_manual():
    """獨立顯示說明書（劇情中拿起說明書時用），蓋在目前畫面上，關閉後返回。"""
    backdrop = get_virtual_snapshot()
    canvas = get_virtual_screen()
    title_font, font = _make_font(48), _make_font(32)
    clock = pygame.time.Clock()
    pygame.event.clear()
    sfx.play("paper")
    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            if handle_window_event(event):
                continue
            if _is_close_event(event):
                sfx.play("paper")
                return
        screen = pygame.display.get_surface()
        canvas.blit(backdrop, (0, 0))
        _draw_manual(canvas, title_font, font)
        _present(screen, canvas)
        pygame.display.flip()


class _Tile:
    """棋盤上一塊方塊的畫面狀態（格子位置在 board.blocks 裡）。"""

    def __init__(self, block, item, img):
        self.item = item
        self.filled = False
        size = (block.w * CELL - 2 * BLOCK_GAP, block.h * CELL - 2 * BLOCK_GAP)
        icon = _fit(img, size[0] - 2 * BLOCK_PAD, size[1] - 2 * BLOCK_PAD)
        colors = (TARGET_FILL, TARGET_EDGE) if block.key == TARGET else (BLOCK_FILL, BLOCK_EDGE)
        self.locked_surf = self._render(size, _silhouette(icon), LOCKED_FILL, LOCKED_EDGE)
        self.filled_surf = self._render(size, icon, *colors)
        self.pos = [float(v) for v in _cell_pos(block)]      # 目前畫在哪裡（左上角，會平滑追上目標）

    @staticmethod
    def _render(size, icon, fill, edge):
        surf = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(surf, fill, surf.get_rect(), border_radius=14)
        pygame.draw.rect(surf, edge, surf.get_rect(), 5, border_radius=14)
        surf.blit(icon, icon.get_rect(center=surf.get_rect().center))
        return surf

    def follow(self, target, dt):
        k = min(1.0, dt / 45)
        self.pos[0] += (target[0] - self.pos[0]) * k
        self.pos[1] += (target[1] - self.pos[1]) * k

    def draw(self, surface):
        surface.blit(self.filled_surf if self.filled else self.locked_surf,
                     (round(self.pos[0]) + BLOCK_GAP, round(self.pos[1]) + BLOCK_GAP))


def _cell_pos(block):
    return BOARD_RECT.left + block.col * CELL, BOARD_RECT.top + block.row * CELL


def _block_rect(block):
    return pygame.Rect(*_cell_pos(block), block.w * CELL, block.h * CELL)


def _block_items(board, rng=random, letter=None):
    """每塊方塊配哪種物品：目標固定是氫化鋁鋰；其他依方向從物品池輪流配（池的順序隨機）。
    letter：情書要不要出現（None = 依 LETTER_CHANCE 隨機）。"""
    if letter is None:
        letter = rng.random() < LETTER_CHANCE
    pools = {True: rng.sample(HORIZONTAL_ITEMS, len(HORIZONTAL_ITEMS)),
             False: rng.sample(VERTICAL_ITEMS, len(VERTICAL_ITEMS))}
    if letter:
        pools[True].insert(0, LETTER_ITEM)                 # 排第一個：橫的方塊再少也一定有一塊情書
    order = sorted(range(len(board.blocks)), key=lambda i: (board.blocks[i].row, board.blocks[i].col))
    used = {True: 0, False: 0}
    items = [None] * len(board.blocks)
    for i in order:
        b = board.blocks[i]
        if b.key == TARGET:
            items[i] = TARGET_ITEM
            continue
        pool = pools[b.horizontal]
        items[i] = pool[used[b.horizontal] % len(pool)]
        used[b.horizontal] += 1
    return items


# ---------------- 這一輪的華容道計畫 ----------------
# 釣魚之前就先決定好這一輪化學館用哪個盤面、每塊方塊是什麼物品，釣魚關卡才知道要釣哪些、各幾個。
# {"level": LEVELS 的索引, "items": [board.blocks 順序的物品名稱]}；跟著存檔走（savegame 的 "plan"）。
_plan = None


def new_plan():
    """抽新的盤面與物品配置（新的一輪開始釣魚前呼叫）。"""
    global _plan
    level_index, level = pick_level()
    board = Board(level["rows"])
    _plan = {"level": level_index, "items": _block_items(board), "filled": []}
    return _plan


def set_plan(plan):
    """讀檔時還原；格式不對（或舊存檔沒有）就重抽。"""
    global _plan
    try:
        level = LEVELS[plan["level"]]
        items = [str(x) for x in plan["items"]]
        if len(items) != len(Board(level["rows"]).blocks) or any(x not in ITEM_IMAGES for x in items):
            raise ValueError
        filled = sorted({int(i) for i in plan.get("filled", []) if 0 <= int(i) < len(items)})
        _plan = {"level": int(plan["level"]), "items": items, "filled": filled}
    except (TypeError, KeyError, IndexError, ValueError):
        new_plan()
    return _plan


def get_plan():
    """這一輪的計畫 {"level", "items", "filled"}。filled：第一階段已經放上剪影的方塊編號，
    中途離開（回去釣魚、去大地圖、時間到重來）都保留，只有新的一輪（new_plan）才清掉。"""
    return _plan or new_plan()


def required_items():
    """這一輪華容道需要的物品與數量 {名稱: 數量}（依 ALL_ITEMS 排序）。"""
    need = Counter(get_plan()["items"])
    return {n: need[n] for n in ALL_ITEMS if need[n]}


def is_complete(names):
    """names（可重複的物品名稱 list）是否已經湊齊 required_items()。"""
    have = Counter(names)
    return all(have[n] >= k for n, k in required_items().items())


def full_inventory():
    """剛好湊齊的物品 list（劇情跳轉、測試用）。"""
    return [n for n, k in required_items().items() for _ in range(k)]


def _board_key(board):
    return tuple((b.col, b.row) for b in board.blocks) + (board.escaped,)


def _draw_hint(target, board, hint, t):
    """提示下一步：該動的方塊外框閃爍，上面一個半透明箭頭往要滑的方向來回移動，目的地畫虛框。"""
    i, d = hint
    r = _block_rect(board.blocks[i])
    pulse = 0.5 + 0.5 * math.sin(t * 6)
    dest = r.move(d[0] * CELL, d[1] * CELL)
    ghost = pygame.Surface(dest.size, pygame.SRCALPHA)
    pygame.draw.rect(ghost, (*HINT_COLOR_ARROW, 50), ghost.get_rect(), border_radius=16)
    pygame.draw.rect(ghost, (*HINT_COLOR_ARROW, 150), ghost.get_rect(), 4, border_radius=16)
    target.blit(ghost, dest)
    pygame.draw.rect(target, HINT_COLOR_ARROW, r.inflate(6, 6), 4 + int(3 * pulse), 18)
    # 箭頭：沿方向從方塊中心滑出去再回來（0 → 0.45 格）
    slide = (t * 1.6) % 1.0
    L = 70
    cx = r.centerx + d[0] * CELL * 0.45 * slide
    cy = r.centery + d[1] * CELL * 0.45 * slide
    px, py = -d[1], d[0]                                  # 垂直方向
    pts = [(cx + d[0] * L, cy + d[1] * L),
           (cx + px * 46, cy + py * 46), (cx + px * 18, cy + py * 18),
           (cx + px * 18 - d[0] * L, cy + py * 18 - d[1] * L),
           (cx - px * 18 - d[0] * L, cy - py * 18 - d[1] * L),
           (cx - px * 18, cy - py * 18), (cx - px * 46, cy - py * 46)]
    layer = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    alpha = int(230 * (1 - slide * 0.6))
    pygame.draw.polygon(layer, (60, 40, 10, alpha), [(x + 3, y + 4) for x, y in pts])
    pygame.draw.polygon(layer, (*HINT_COLOR_ARROW, alpha), pts)
    target.blit(layer, (0, 0))


def _block_at(board, pos):
    """滑鼠（虛擬座標）底下是第幾塊；沒有就回傳 None。"""
    for i, b in enumerate(board.blocks):
        if _block_rect(b).collidepoint(pos):
            return i
    return None


def _drag_block(board, i, want):
    """讓第 i 塊盡量靠近 want（左上角虛擬座標）：超過半格就合法地移動一格，一次只走一格。
    回傳 (走了幾格, 要畫在哪裡)。"""
    b = board.blocks[i]
    moved = 0
    while True:
        cx, cy = _cell_pos(b)
        dx, dy = want[0] - cx, want[1] - cy
        options = [(abs(dx), (1 if dx > 0 else -1, 0)), (abs(dy), (0, 1 if dy > 0 else -1))]
        options.sort(key=lambda o: -o[0])                 # 先試拖得比較遠的方向
        for dist, d in options:
            if dist > CELL / 2 and board.move(i, d):      # 用 >：剛好半格時才不會來回跳個不停
                moved += 1
                break
        else:
            for dist, d in options:                       # 不到半格：只能往走得通的方向露出一點
                if board.can_move(i, d):
                    part = min(dist, CELL / 2)
                    return moved, (cx + d[0] * part, cy + d[1] * part)
            return moved, (cx, cy)
        if board.escaped:
            return moved, _cell_pos(b)


def _click_block(board, i, pos):
    """點一下方塊：往可以走的方向滑一格；有多個方向時，走離點擊位置最近的那一側。"""
    r = _block_rect(board.blocks[i])
    edge = {(0, 1): r.bottom - pos[1], (0, -1): pos[1] - r.top,
            (-1, 0): pos[0] - r.left, (1, 0): r.right - pos[0]}
    dirs = [d for d in DIRS if board.can_move(i, d)]
    return bool(dirs) and board.move(i, min(dirs, key=edge.get))


def _draw_board(target, highlight_exit):
    """木框正方形棋盤；右側第 3 列留出口（缺口＋往右的箭頭）。"""
    outer = BOARD_RECT.inflate(2 * FRAME_W, 2 * FRAME_W)
    pygame.draw.rect(target, FRAME_COLOR, outer, border_radius=12)
    pygame.draw.rect(target, FRAME_EDGE, outer, 4, border_radius=12)
    pygame.draw.rect(target, BOARD_COLOR, BOARD_RECT)
    pygame.draw.rect(target, BOARD_COLOR, EXIT_RECT)
    for y in (EXIT_RECT.top - 4, EXIT_RECT.bottom):
        pygame.draw.rect(target, FRAME_EDGE, (EXIT_RECT.x, y, FRAME_W, 4))
    color = ACCENT if highlight_exit else (150, 125, 95)
    x = EXIT_RECT.right + 10
    for k in (-1, 0, 1):                                      # 出口箭頭（往右）
        y = EXIT_RECT.centery + k * 36
        pygame.draw.polygon(target, color, [(x, y - 14), (x, y + 14), (x + 16, y)])


def _draw_fish_button(target, font, hover):
    _panel(target, FISH_RECT, (70, 50, 20, 240) if hover else (10, 10, 25, 210),
           ACCENT if hover else SLOT_BORDER, 4, 18)
    _draw_button_lines(target, FISH_RECT, FISH_LABEL,
                       [ACCENT if hover or k else TEXT_COLOR for k in range(len(FISH_LABEL))])


def _draw_button_lines(target, rect, lines, colors, size=32, pad=18):
    """按鈕裡上下兩行字；英文較長時每行各自縮字，左右至少留 pad。"""
    from scenes.dialogue_scene import render_fit
    surfs = [render_fit(text, size, c, rect.width - 2 * pad, max_lines=1) for text, c in zip(lines, colors)]
    gap = 8
    y = rect.centery - (sum(s.get_height() for s in surfs) + gap * (len(surfs) - 1)) // 2
    for s in surfs:
        target.blit(s, s.get_rect(midtop=(rect.centerx, y)))
        y += s.get_height() + gap


def _draw_reset_button(target, font, hover, rect=RESET_RECT, lines=RESET_LABEL, active=False):
    _panel(target, rect, (70, 50, 20, 240) if hover or active else (10, 10, 25, 210),
           ACCENT if hover or active else SLOT_BORDER, 4, 18)
    _draw_button_lines(target, rect, lines,
                       [ACCENT if hover or active or not k else HINT_COLOR for k in range(len(lines))])


def _draw_map_button(target, font, hover):
    draw_map_button(target, MAP_RECT, hover)


def run_alchemy(items=None, time_left_sec=None, skip_matching=False):
    """執行小遊戲（配對 → 華容道）。氫化鋁鋰推出出口回傳 True；時間到回傳 False；
    玩家按「回成功湖釣魚」回傳 "fish"；按右下角「大地圖」回傳 "map"。
    items：釣到的物品名稱 list，可以重複（None = 剛好湊齊，測試用）。
    time_left_sec、skip_matching：測試用（debug_levels）—— 倒數從幾秒開始、直接從第二階段（華容道）開始。
    盤面與每塊的物品來自這一輪的計畫 get_plan()（釣魚前就決定好，釣魚關卡照它算要釣什麼）。"""
    plan = get_plan()
    need = required_items()
    have = Counter(full_inventory() if items is None else items)
    owned = {n for n in need if have[n] > 0}
    missing = [n for n in need if have[n] < need[n]]

    canvas = get_virtual_screen()
    clock = pygame.time.Clock()

    bg = _load_bg()
    font = _make_font(32)
    big_font = _make_font(48)
    images = {n: _load_item(n) for n in ALL_ITEMS}
    icons = {n: _fit(img, SLOT_SIZE - 2 * ICON_PAD, SLOT_SIZE - 2 * ICON_PAD) for n, img in images.items()}
    drag_icons = {n: _fit(img, DRAG_SIZE, DRAG_SIZE) for n, img in images.items()}

    level_index = plan["level"]
    level = LEVELS[level_index]
    print(f"[alchemy_scene] 盤面 level_index = {level_index}（{level['name']}，最少 {level['min_moves']} 步），"
          f"需要 {need}，持有 {dict(have)}")
    board = Board(level["rows"])              # 第一階段的剪影、第二階段的方塊都是這一個 board
    tiles = [_Tile(b, item, images[item]) for b, item in zip(board.blocks, plan["items"])]
    solver = Solver.for_board(board)         # 同一組盤面只算一次（重玩、Reset 都直接用）
    hint_for = None                          # 按「提示」時的盤面；盤面還是它就顯示箭頭，推了就收起來
    next_move, hint_key = None, None         # 目前提示的最佳下一步 (方塊, 方向)，以及它是算哪個盤面的

    # 上方物品欄：置中排成一排
    # 上方物品欄：只放這一輪盤面用得到的物品，置中排成一排
    row_w = len(need) * SLOT_SIZE + (len(need) - 1) * SLOT_GAP
    left = (SCREEN_W - row_w) // 2
    slots = {n: pygame.Rect(left + k * (SLOT_SIZE + SLOT_GAP), SLOT_TOP, SLOT_SIZE, SLOT_SIZE)
             for k, n in enumerate(need)}

    def left_count(name):
        """物品欄裡這種物品還能放幾個（拖在手上的不算）：持有數量和還沒填的格數取小的。"""
        filled = sum(t.item == name and t.filled for t in tiles)
        empty = sum(t.item == name and not t.filled for t in tiles)
        return max(0, min(have[name] - filled, empty) - (dragging == name))

    # 上次已經放上剪影的物品留在原位（物品欄扣掉，不會重複出現）；萬一持有數量不夠就只還原夠的部分
    placed = Counter()
    for i in plan.setdefault("filled", []):
        item = tiles[i].item
        if placed[item] < have[item]:
            tiles[i].filled = True
            placed[item] += 1
    if skip_matching:
        for t in tiles:
            t.filled = True
    plan["filled"] = [i for i, t in enumerate(tiles) if t.filled]

    remaining_ms = (settings.diff("alchemy_time_sec") if time_left_sec is None else time_left_sec) * 1000   # 難度：settings.DIFFICULTY
    unlocked = all(t.filled for t in tiles)   # False：第一階段（配對）；True：第二階段（華容道）
    dragging = None             # 第一階段：正在拖曳的物品名稱
    drag_offset = (0, 0)
    returning = None            # 放錯後彈回物品欄的動畫：[物品名稱, x, y]
    sliding = None              # 第二階段：正在拖曳第幾塊
    grab = press_pos = (0, 0)   # 抓在方塊的哪裡、按下時的位置
    slide_moved = False         # 這次按住期間有沒有拖動過（沒有就算點擊）
    slide_pos = None            # 拖曳中的方塊要畫在哪裡
    mouse = (0, 0)
    toast_ms = 0
    success_ms = None           # 成功後停留一下再結束
    manual_open = False         # 閱讀說明書時倒數照常進行
    wrong_bag_count = 0         # 「漁父的包包」放錯幾次
    last_tick = None            # 最後 10 秒每秒響一次
    ta = None                   # 最後 30 秒沿邊緣散步的小助教（None = 還沒出現）
    mercy = None                # 點到小助教之後：None → "dialogue"（播對話）→ "auto"（照最短解自動推）
    auto_ms = 0

    music.play("tension")
    pygame.key.stop_text_input()
    pygame.event.clear()
    clock.tick()                # 載入圖片的時間不算進倒數

    while True:
        dt = clock.tick(60)
        toast_ms = max(0, toast_ms - dt)
        if success_ms is None and mercy is not None:
            pass                                    # 點到小助教之後倒數暫停
        elif success_ms is None:
            remaining_ms -= dt
            if remaining_ms <= 0:
                sfx.stop_fisherman_sound()
                sfx.play("timeout")
                return False
            secs_left = (remaining_ms + 999) // 1000
            if secs_left <= 10 and secs_left != last_tick:
                last_tick = secs_left
                sfx.play("tick")
            if unlocked and ta is None and remaining_ms <= TA_PEEK_SEC * 1000:
                ta = _WalkingTA()
            elif ta is not None:
                ta.update(dt)
        else:
            success_ms -= dt
            if success_ms <= 0:
                sfx.stop_fisherman_sound()
                return True

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            # 拖曳途中的移動與放開一定由這裡處理，不讓左上角的按鈕攔走（否則物品會黏在滑鼠上）
            held = (dragging or sliding is not None) and event.type in (
                pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP)
            if not held and handle_window_event(event):
                continue
            if event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True) or mouse
                if sliding is not None:
                    if max(abs(mouse[0] - press_pos[0]), abs(mouse[1] - press_pos[1])) > CLICK_SLOP:
                        slide_moved = True
                    if slide_moved:
                        steps, slide_pos = _drag_block(
                            board, sliding, (mouse[0] - grab[0], mouse[1] - grab[1]))
                        if steps:
                            sfx.play("slide")
            elif success_ms is not None or mercy is not None:
                continue                            # 過關停留中／助教接手中：不能再操作
            elif manual_open:
                if _is_close_event(event):
                    manual_open = False
                    sfx.play("paper")
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                vpos = screen_to_virtual(event.pos)
                if vpos is None:
                    continue
                mouse = vpos
                if ta is not None and ta.clickable() and ta.rect().collidepoint(mouse):
                    # 彩蛋：點到小助教 → 倒數暫停、解鎖成就，這一幀畫完後播對話，接著自動解
                    mercy, ta = "dialogue", None
                    sliding = hint_for = None
                    sfx.stop_fisherman_sound()
                    sfx.play("pickup")
                    achievements.unlock("ta_mercy")
                    print("[alchemy_scene] 點到小助教：成就「你太菜了」，助教接手")
                elif MANUAL_ICON_RECT.collidepoint(mouse):
                    manual_open = True
                    sfx.play("paper")
                elif missing and not unlocked and FISH_RECT.collidepoint(mouse):
                    sfx.stop_fisherman_sound()
                    sfx.play("cancel")
                    return "fish"
                elif MAP_RECT.collidepoint(mouse):
                    sfx.stop_fisherman_sound()
                    sfx.play("cancel")
                    return "map"
                elif unlocked and success_ms is None and RESET_RECT.collidepoint(mouse):
                    # 棋盤瞬間回到第二階段的初始盤面；倒數不重算、已填裝的物品保持完成
                    board = Board(level["rows"])
                    for b, t in zip(board.blocks, tiles):
                        t.pos = [float(v) for v in _cell_pos(b)]
                    sliding = hint_for = None
                    if ta is not None:
                        ta = _WalkingTA()                # 重置：助教的登場循環也從頭開始
                    sfx.play("slide")
                elif unlocked and success_ms is None and HINT_RECT.collidepoint(mouse):
                    hint_for = _board_key(board)                # 提示一步
                    sfx.play("pickup")
                elif unlocked:
                    sliding = _block_at(board, mouse)
                    if sliding is not None:
                        x, y = slide_pos = _cell_pos(board.blocks[sliding])
                        grab, press_pos, slide_moved = (mouse[0] - x, mouse[1] - y), mouse, False
                else:
                    for n, r in slots.items():
                        if r.collidepoint(mouse) and left_count(n) > 0:
                            dragging = n
                            drag_offset = (mouse[0] - r.centerx, mouse[1] - r.centery)
                            sfx.play("pickup")
                            break
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                mouse = screen_to_virtual(event.pos, clamp=True) or mouse
                if dragging:
                    i = _block_at(board, mouse)
                    if i is not None and tiles[i].item == dragging and not tiles[i].filled:
                        tiles[i].filled = True
                        plan["filled"] = sorted(plan["filled"] + [i])     # 記在這一輪的計畫裡（離開再回來還在）
                        if dragging == "漁父的包包":           # 包包放對：隨機一句漁夫語音（1～4）
                            sfx.play_random_fisherman_sound(f"化學館放入「{dragging}」")
                        if all(t.filled for t in tiles):
                            unlocked = True
                            toast_ms = UNLOCK_TOAST_MS
                            sfx.play("success")
                        else:
                            sfx.play("drop")
                            if missing and not any(left_count(n) > 0 for n in need):
                                toast_ms = UNLOCK_TOAST_MS            # 有的都放完了，但還缺材料
                    else:
                        returning = [dragging, mouse[0] - drag_offset[0], mouse[1] - drag_offset[1]]
                        if i is not None and tiles[i].item != dragging:       # 放到別種物品的剪影上
                            sfx.play("buzz")
                            if dragging == "漁父的包包":                # 包包放錯（第一次起每次）：隨機一句漁夫語音
                                wrong_bag_count += 1
                                sfx.play_random_fisherman_sound(
                                    f"化學館第 {wrong_bag_count} 次放錯「{dragging}」")
                        else:
                            sfx.play("cancel")
                    dragging = None
                elif sliding is not None:
                    if not slide_moved and _click_block(board, sliding, mouse):
                        sfx.play("slide")
                    sliding = None

            if board.escaped and success_ms is None:
                success_ms = SUCCESS_MS
                sliding = None
                sfx.stop_fisherman_sound()
                sfx.play("success")

        # ---------------- 助教自動解：照 BFS 最短解一格一格推 ----------------
        if mercy == "auto" and success_ms is None:
            auto_ms -= dt
            if auto_ms <= 0:
                mv = solver.next_move(board)
                if mv is not None and board.move(*mv):
                    sfx.play("slide")
                    auto_ms = AUTO_STEP_MS
                else:
                    print("[alchemy_scene] 自動解找不到下一步，直接過關")
                if mv is None or board.escaped:
                    success_ms = SUCCESS_MS
                    sfx.play("success")

        # ---------------- 提示（背景求解＋閒置計時） ----------------
        if not solver.done:
            solver.step(SOLVER_BUDGET_MS)
        key = _board_key(board)
        show_hint = (unlocked and success_ms is None and mercy is None and sliding is None
                     and not manual_open and hint_for == key)
        if show_hint and hint_key != key:
            next_move = solver.next_move(board)               # 求解器還沒算完時是 None，算完下一幀就有
            hint_key = key if next_move is not None else None
        if not show_hint:
            hint_key = None

        # ---------------- 動畫 ----------------
        for i, (b, t) in enumerate(zip(board.blocks, tiles)):
            if board.escaped and t.item == TARGET_ITEM:
                t.pos[0] += 0.9 * dt                          # 推出右側出口：一路滑出畫面
            else:
                t.follow(slide_pos if i == sliding else _cell_pos(b), dt)
        if returning:
            sx, sy = slots[returning[0]].center
            k = min(1.0, dt / 60)
            returning[1] += (sx - returning[1]) * k
            returning[2] += (sy - returning[2]) * k
            if abs(sx - returning[1]) + abs(sy - returning[2]) < 6:
                returning = None

        # ---------------- 繪製 ----------------
        screen = pygame.display.get_surface()
        target = canvas
        target.blit(bg, (0, 0))

        # 物品欄（右下角數字：還剩幾個要放）
        hover_name = None
        for n, r in slots.items():
            _panel(target, r, SLOT_COLOR, SLOT_BORDER, 3, 14)
            count = left_count(n)
            if n not in owned:                                        # 沒釣到：淡淡的「？」
                q = big_font.render("？", FONT_ANTIALIAS, (120, 120, 150))
                target.blit(q, q.get_rect(center=r.center))
                if r.collidepoint(mouse) and not dragging:
                    hover_name = n
                continue
            if count <= 0:
                continue
            ic = icons[n]
            target.blit(ic, ic.get_rect(center=r.center))
            if count > 1:
                num = font.render(f"x{count}", FONT_ANTIALIAS, TEXT_COLOR)
                nr = num.get_rect(bottomright=(r.right - 12, r.bottom - 8))
                _panel(target, nr.inflate(12, 4), (0, 0, 0, 200), SLOT_BORDER, 2, 6)
                target.blit(num, nr)
            if r.collidepoint(mouse) and not dragging:
                hover_name = n

        # 棋盤與方塊
        _draw_board(target, unlocked)
        for t in tiles:
            t.draw(target)
        if show_hint and next_move is not None and hint_key == key:
            _draw_hint(target, board, next_move, pygame.time.get_ticks() / 1000)
        if dragging:
            i = _block_at(board, mouse)
            if i is not None and not tiles[i].filled:
                pygame.draw.rect(target, ACCENT, _block_rect(board.blocks[i]).inflate(-4, -4), 6, 16)

        _draw_manual_icon(target, font,
                          not dragging and not manual_open and MANUAL_ICON_RECT.collidepoint(mouse))
        if unlocked and success_ms is None and mercy is None:
            _draw_reset_button(target, font, sliding is None and not manual_open and RESET_RECT.collidepoint(mouse))
            _draw_reset_button(target, font, sliding is None and not manual_open and HINT_RECT.collidepoint(mouse),
                               HINT_RECT, HINT_LABEL, active=show_hint)
        if missing and not unlocked:
            _draw_fish_button(target, font, not dragging and not manual_open and FISH_RECT.collidepoint(mouse))
        if success_ms is None and mercy is None:
            _draw_map_button(target, font, not dragging and sliding is None and not manual_open
                             and MAP_RECT.collidepoint(mouse))
        _draw_timer(target, big_font, font, remaining_ms)
        if ta is not None and success_ms is None and mercy is None:
            ta.draw(target, font, ta.clickable() and not dragging and sliding is None and not manual_open
                    and ta.rect().collidepoint(mouse))

        # 下方提示
        if success_ms is not None:
            ok = big_font.render(TA_MERCY_TEXT if mercy else "成功！", FONT_ANTIALIAS, ACCENT)
            okr = ok.get_rect(midright=(BOARD_RECT.left - 100, BOARD_RECT.centery))
            _panel(target, okr.inflate(40, 16), (0, 0, 0, 190), ACCENT, 3, 10)
            target.blit(ok, okr)
        else:
            if toast_ms:
                text, color = (UNLOCK_TOAST, ACCENT) if unlocked else (MISSING_TOAST, WARN_COLOR)
            elif mercy is not None:
                text, color = "助教示範中……", HINT_COLOR_ARROW
            elif unlocked and show_hint and next_move is not None and hint_key == key:
                text, color = f"提示：照箭頭推一格（最少還要 {solver.steps_left(board)} 步）", HINT_COLOR_ARROW
            elif unlocked and show_hint:
                text, color = "提示計算中……", HINT_COLOR_ARROW
            elif unlocked:
                text, color = "拖曳或點擊方塊，把紅色的氫化鋁鋰推出右側出口（卡住可以按「提示」）", HINT_COLOR
            else:
                text, color = "將物品拖曳到形狀相符的剪影上（點擊說明書可閱讀）", HINT_COLOR
            hint = font.render(text, FONT_ANTIALIAS, color)
            hr = hint.get_rect(midbottom=(SCREEN_W // 2, SCREEN_H - 20))
            _panel(target, hr.inflate(32, 10), (0, 0, 0, 150), color, 2, 8)
            target.blit(hint, hr)

        if hover_name:
            label = font.render(hover_name if hover_name in owned else "？？？（還沒釣到）",
                                FONT_ANTIALIAS, TEXT_COLOR)
            lr = label.get_rect(midtop=(slots[hover_name].centerx, slots[hover_name].bottom + 8))
            _panel(target, lr.inflate(24, 8), (0, 0, 0, 220), SLOT_BORDER, 2, 8)
            target.blit(label, lr)

        # 拖曳中／彈回中的物品畫在最上層
        if returning:
            ic = drag_icons[returning[0]]
            target.blit(ic, ic.get_rect(center=(round(returning[1]), round(returning[2]))))
        if dragging:
            ic = drag_icons[dragging]
            target.blit(ic, ic.get_rect(center=(mouse[0] - drag_offset[0], mouse[1] - drag_offset[1])))

        if manual_open:
            _draw_manual(target, big_font, font)
            _draw_timer(target, big_font, font, remaining_ms)   # 閱讀時仍看得到時間

        _present(screen, canvas)
        pygame.display.flip()

        if mercy == "dialogue":
            # 對話直接疊在現在的盤面上（不切場）；播完照 BFS 最短解自動推，對話的時間不算進倒數
            play_dialogue("alchemy_ta_mercy", bg_surface=canvas.copy())
            solver.solve_now()
            mercy, auto_ms = "auto", AUTO_START_MS
            pygame.key.stop_text_input()
            pygame.event.clear()
            clock.tick()


# 拼好底片後找化學館：第一次走進化學館之前不出箭頭，任務欄固定是 CHEM_OBJECTIVE；
# 待在大地圖上的時間累計（去釣魚不算、回來接著算）到了就在任務欄下方出現提示
CHEM_OBJECTIVE = "前往底片上的地點"
CHEM_HINTS = [
    (60, "打開底片，跟地圖上的建築比比看。"),
    (120, "底片上的那棟樓是化學館。"),
]


def play_alchemy_chapter(items=None, on_items_changed=None, start="湖畔碼頭", find_first=True):
    """化學館整章：劇情 → 小遊戲 → 依結果播放結局。成功回傳 True。
    缺材料時可以回成功湖補釣；補釣後呼叫 on_items_changed(新的物品名稱 list)（main.py 用來存檔）。
    start：大地圖起點（門口名稱或 (x, y)）。
    find_first：第一次走進化學館之前不出箭頭、任務欄寫 CHEM_OBJECTIVE、時間到給 CHEM_HINTS 提示。"""
    from scenes import campus_map
    from scenes.campus_map import walk_to
    from scenes import fishing_scene
    from scenes.fishing_scene import play_fishing

    finding = find_first           # 還沒找到化學館（第一次走進去之前）
    elapsed = 0.0                  # 找化學館時累計待在大地圖上的秒數

    def walk(order, start, objective):
        nonlocal finding, elapsed
        if not finding:                            # film=True：左下角有「底片」按鈕可以看拼好的底片
            return walk_to(order, start=start, objective=objective, film=True)
        result = walk_to(order, start=start, objective=CHEM_OBJECTIVE, arrow_delay={"化學館": float("inf")},
                         hints=CHEM_HINTS, hint_elapsed=elapsed, film=True)
        elapsed += campus_map.last_elapsed
        if result == "化學館":
            finding = False
        return result

    def campus(start, first, objective=None):
        """校園大地圖：化學館、湖畔碼頭都能進（first 是主要目的地，箭頭兩邊都有）。
        走進湖畔碼頭 → 補釣（物品可以重複釣到）→ 回到大地圖；走進化學館才結束。"""
        nonlocal items
        order = [first] + [d for d in ("化學館", "湖畔碼頭") if d != first]
        while walk(order, start, objective) == "湖畔碼頭":
            music.play("lake")
            items = [it["name"] for it in play_fishing(show_instructions=False, owned=items)]
            if on_items_changed:
                on_items_changed(items)
            if fishing_scene.last_fished_out:            # 補釣湊齊後又釣起一次 → 離散數學老師
                play_dialogue("fishing_quit")
            start, order, objective = "湖畔碼頭", ["化學館", "湖畔碼頭"], "帶著材料回化學館"
        music.play("lab")

    play_dialogue("alchemy_find_clue")
    campus(start, "化學館")                        # 找化學館（finding 時不出箭頭、給提示）；也可以回去再釣
    play_dialogue("alchemy_enter")
    play_dialogue("alchemy_device", events={"show_manual": show_manual})
    while (result := run_alchemy(items)) in ("fish", "map"):
        if on_items_changed:                       # 存檔：已經放上剪影的物品（get_plan()["filled"]）一起存
            on_items_changed(items)
        if result == "fish":
            campus("化學館", "湖畔碼頭", "回成功湖補釣材料")
        else:
            campus("化學館", "化學館", "前往成功湖補釣，或回到化學館")
    if result:
        sfx.stop_fisherman_sound()
        play_dialogue("alchemy_succeed")
        play_dialogue("ending_succeed")
        return True
    sfx.stop_fisherman_sound()
    play_dialogue("alchemy_failed")
    return False


if __name__ == "__main__":
    init_display("Alchemy Test")
    play_alchemy_chapter()
    pygame.quit()