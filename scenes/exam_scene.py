"""機考關卡（Computer Exam Chapter）：找教室 → 紙條 → NTHU OJ，接在釣魚關卡之前。

流程（由 play_exam_chapter 串起）：
    puzzle_find_room → [找教室 60 秒：點門 → 座位表 → 點符合規則的空位；題組每次隨機產生]
        點錯空位              → 紅線＋紅框標出一位衝突的已入座者（0.5 秒淡出，不顯示文字），扣秒數
        剩 35 秒              → 助教提示「回憶一下之前學過的八皇后!」
        剩 15 秒              → 依玩家當下開著的教室：干擾教室 → 排除這間；正確教室 → 「就是這間!快找」；
                                在走廊（沒開任何教室）→ 隨機排除一間干擾教室
        超時                  → 記一次失敗（見下）
        找到正確座位          → puzzle_find_room_correct（播到「發現紙條」時彈出紙條：OJ 帳號＋對折才看得出的密碼）
                              → [NTHU OJ（scenes/nthu_oj.py）COMPUTER_SEC 秒：登入 → Contest 選題 → 修 bug → Submit]
        All Accepted          → puzzle_succeed → 舊紙地圖一筆畫解謎（scenes/euler_map.py）→ 獲得「文件」道具
        超時                  → 記一次失敗（見下）；登入失敗、Not Accepted 都不算失敗，可以一直重試
    失敗累計達 TLE_ENDING_FAILS 次（目前 3 次）→ 回傳 None，由 main.py 播 TLE 結局；
    未達次數 → 直接出現按鈕重來（找教室失敗：重新找教室；OJ 超時：回到拿到紙條處）

用法：
    from scenes.exam_scene import play_exam_chapter
    item = play_exam_chapter()      # 回傳 {"name": "文件", "text": ...}；進 TLE 結局時回傳 None
"""
import random
import sys

import pygame

from scenes import music, sfx
from scenes.alchemy_scene import _panel
from scenes.eight_queens import generate_rooms, nearest_conflict
from scenes.euler_map import run_euler_map
from scenes.dialogue_scene import (
    ASSET_DIR, FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present, _wrap,
    get_virtual_screen, get_virtual_snapshot, handle_window_event, init_display,
    play_dialogue, screen_to_virtual,
)

# ---------------- 可調整設定 ----------------
FIND_ROOM_SEC = 60            # 階段一：找教室 1 分鐘
COMPUTER_SEC = 300            # 階段三：NTHU OJ（登入＋選題＋debug）5 分鐘
SEAT_PENALTY_SEC = 5          # 點錯座位扣的秒數（0 = 不扣）
TLE_ENDING_FAILS = 3          # 這一輪上機考累計失敗（超時）幾次就強制進 TLE 結局
# 紙條上的 OJ 帳密：每次拿到紙條（進關、重來）都重新隨機產生，見 new_oj_credentials()
# 帳號 = OJ_USER_PREFIX + 3 位數字；密碼 = OJ_PW_LEN 碼英數混合（至少 1 個英文、1 個數字），
# 只用 OJ_PW_CHARS 裡的字：每個字畫成 7 段顯示時都長得不一樣，也排除 0/O、1/l/I、5/S、6/b、8/B 這類容易看錯的
OJ_USER_PREFIX = "s115062"
OJ_PW_LEN = (6, 8)
OJ_PW_DIGITS = "234579"
OJ_PW_LETTERS = "AbCdEFHJLPUnrt"
OJ_PW_CHARS = OJ_PW_DIGITS + OJ_PW_LETTERS

BG_FIND_ROOM = "bg_game_find_room.png"
BG_COMPUTER = "bg_computer.png"          # 還沒有圖檔時會自動用程式畫的佔位桌面
DOOR_IDLE = "obj_idle_find_room_door.png"
DOOR_SELECT = "obj_select_find_room_door.png"

# 座位表：ROWS x COLS；Row 1 最靠近黑板；Col 1~8 由左至右，兩兩一組
# 已入座的人每次進關隨機產生（scenes/eight_queens.py）
ROWS, COLS = 8, 8
DOOR_NAMES = ["教室一", "教室二", "教室三"]    # 門上的標示（依位置由左至右，固定不變）
WRONG_SEAT_TEXT = "這不是我的座位！請再確認規則"

# 點錯空位：被點的空位與一位衝突的已入座者之間畫紅線＋紅框（只有視覺，不顯示衝突類型文字）
CONFLICT_FLASH_MS = 500       # 紅線／紅框淡出時間

# 助教提示（依剩餘秒數觸發，每次進關各觸發一次）
TA_HINT_MS = 4500             # 對話氣泡顯示多久（最後 0.5 秒淡出）
TA_HINT_RECALL_SEC = 35
TA_HINT_RECALL_TEXT = "回憶一下之前學過的八皇后!"
TA_HINT_EXCLUDE_SEC = 15      # 依玩家當下開著的教室決定（見 _exclude_hint）
TA_HINT_EXCLUDE_TEXT = "這間不是，快找其他兩間!"      # 開著干擾教室（排除這間）或在走廊（隨機排除一間）
TA_HINT_CORRECT_TEXT = "就是這間!快找"               # 開著的剛好是正確教室：不排除任何一間
TA_IMG = "char_TA_talk.png"
TA_RECT = pygame.Rect(0, 0, 180, 205)      # 右下角，在座位表彈窗（右緣 x=1710）外側
TA_RECT.bottomright = (SCREEN_W - 16, SCREEN_H - 8)
TA_BUBBLE = pygame.Rect(0, 0, 320, 150)    # 頭像上方；座位區右緣約 x=1558、三扇門右緣約 x=1561，都不會蓋到
TA_BUBBLE.bottomright = (SCREEN_W - 20, TA_RECT.top - 18)

# 座位規則文件：內容之後在這裡填入（\n 換行）
RULES_TITLE = "座位規則"
RULES_TEXT = (
    "為避免同學們上機考作弊，請依照以下規則入座。\n"
    "\n"
    "一、同一行不能有人。\n"
    "二、同一列不能有人。\n"
    "三、對角線也不能坐人。\n"
    "四、最後，需要計算紙可以跟助教拿喔\\(･◡･)/。"
)
RULES_BTN_LABEL = "座位規則"
RULES_BTN = pygame.Rect(20, SCREEN_H - 110, 180, 80)          # 找教室畫面左下角（座位表彈窗外側）

# 獲得的「文件」道具：內容之後在這裡填入
DOC_NAME = "文件"
DOC_TITLE = "文件"
DOC_TEXT = "資料夾裡是一張地圖。"
DOC_IMAGE = "obj_map"          # assets/obj/obj_map.(png|jpg)，副檔名自動比對

# 版面
DOOR_H = 560
PANEL = pygame.Rect(0, 0, 1500, 900)
PANEL.center = (SCREEN_W // 2, SCREEN_H // 2)
CLOSE_RECT = pygame.Rect(0, 0, 64, 64)
CLOSE_RECT.topright = (PANEL.right - 24, PANEL.top + 24)
SEAT_W, SEAT_H = 96, 66       # 座位區外框固定約 1136 x 612
ROW_PITCH = 78
IN_GAP, AISLE = 14, 104
GRID_W = COLS * SEAT_W + (COLS // 2) * IN_GAP + (COLS // 2 - 1) * AISLE
GRID_LEFT = PANEL.centerx - GRID_W // 2 + 30
GRID_TOP = PANEL.top + 215

NOTE_RECT = pygame.Rect(0, 0, 1200, 560)
NOTE_RECT.center = (SCREEN_W // 2, SCREEN_H // 2)

TEXT = (255, 255, 255)
HINT = (220, 220, 220)
WARN = (255, 90, 90)
GOLD = (255, 230, 150)
INK = (60, 40, 30)
PAPER = (245, 232, 196)
ORANGE = (232, 118, 24)
# --------------------------------------------


def _quit():
    pygame.quit()
    sys.exit()


# ---------------- 素材 ----------------
def _load_img(folder, name):
    try:
        return pygame.image.load(str(ASSET_DIR / folder / name)).convert_alpha()
    except (FileNotFoundError, pygame.error):
        print(f"[exam_scene] 找不到素材：{ASSET_DIR / folder / name}（使用佔位圖）")
        return None


def _placeholder_computer_bg():
    bg = pygame.Surface((SCREEN_W, SCREEN_H))
    for y in range(SCREEN_H):                       # 藍色漸層桌面
        t = y / SCREEN_H
        pygame.draw.line(bg, (int(30 + 20 * t), int(80 + 60 * t), int(150 + 60 * t)),
                         (0, y), (SCREEN_W, y))
    pygame.draw.rect(bg, (25, 30, 45), (0, SCREEN_H - 70, SCREEN_W, 70))   # 工作列
    pygame.draw.rect(bg, (70, 130, 220), (16, SCREEN_H - 58, 46, 46), border_radius=8)
    return bg


def _load_bg(name):
    img = _load_img("bg", name)
    if img is None:
        return _placeholder_computer_bg() if name == BG_COMPUTER else _blank_bg()
    return img.convert()


def _blank_bg():
    bg = pygame.Surface((SCREEN_W, SCREEN_H))
    bg.fill((40, 40, 50))
    return bg


def _scaled_to_height(img, h):
    return pygame.transform.smoothscale(img, (int(img.get_width() * h / img.get_height()), h))


# ---------------- 畫面輸出（相容視窗縮放） ----------------
class _Frame:
    """每個 loop 開頭 begin() 取得 1920x1080 虛擬畫布繪圖目標，結尾 end() 完成等比縮放與 flip。"""

    def __init__(self):
        self.canvas = get_virtual_screen()
        self.screen = None

    def begin(self):
        self.screen = pygame.display.get_surface()
        return self.canvas

    def end(self):
        _present(self.screen, self.canvas)
        pygame.display.flip()


def _draw_timer(target, font, remaining_ms, label):
    secs = max(0, (remaining_ms + 999) // 1000)
    color = WARN if secs <= 10 else TEXT
    t = font.render(f"{secs // 60:02d}:{secs % 60:02d}", FONT_ANTIALIAS, color)
    r = t.get_rect(topright=(SCREEN_W - 50, 40))
    _panel(target, r.inflate(40, 20), (0, 0, 0, 150), (180, 180, 255), 3, 12)
    target.blit(t, r)
    if label:
        lab = _make_font(32).render(label, FONT_ANTIALIAS, HINT)
        target.blit(lab, lab.get_rect(topright=(r.right, r.bottom + 22)))


def _tick_sound(state, remaining_ms):
    secs = (remaining_ms + 999) // 1000
    if secs <= 10 and secs != state.get("last") and remaining_ms > 0:
        state["last"] = secs
        sfx.play("tick")


# ---------------- TLE 大字 ----------------
TLE_HOLD_MS = 1800            # TLE 大字停留時間（1.5~2 秒）
TLE_TEXT_SIZE = 192           # 釣魚「沒釣到」是 96；這裡放大一倍。Unifont 請用 16 的倍數
TLE_OUTLINE_PX = 6
_tle_text = True              # 這次超時要不要顯示 TLE 大字（play_exam_chapter 設定：只有最後一次失敗才顯示）


def _show_tle(bg, color=None, hold_ms=TLE_HOLD_MS):
    """時間到：畫面只留背景（所有彈窗關閉、無法操作），中央顯示描邊大字 TLE，停留後返回。
    預設風格與釣魚關卡「沒釣到東西。」一致：白字 + 黑色描邊（共用 fishing_scene._outlined）；
    color / hold_ms 可改字色與停留時間（NTHU OJ 用紅字 1.5 秒）。每次出現都把成就統計 tle_count +1。"""
    from scenes.fishing_scene import _outlined
    from scenes.dialogue_scene import TEXT_COLOR
    import achievements
    achievements.add_stat("tle_count")
    if not _tle_text:                     # 還沒到最後一次失敗：只響超時音效，不顯示 TLE
        sfx.play("timeout")
        return
    frame = _Frame()
    clock = pygame.time.Clock()
    surf = _outlined(_make_font(TLE_TEXT_SIZE), "TLE", color or TEXT_COLOR, TLE_OUTLINE_PX)
    sfx.play("timeout")
    pygame.event.clear()
    clock.tick()
    elapsed = 0
    while elapsed < hold_ms:
        elapsed += clock.tick(60)
        for event in pygame.event.get():      # 只處理關閉視窗與視窗縮放，其餘點擊/按鍵一律忽略
            if event.type == pygame.QUIT:
                _quit()
            handle_window_event(event)
        target = frame.begin()
        target.blit(bg, (0, 0))
        target.blit(surf, surf.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2)))
        frame.end()
    pygame.event.clear()


# ---------------- 座位表 ----------------
def _seat_rect(row, col):
    """row / col 皆從 1 起算。兩兩一組，組間有走道。"""
    group, k = divmod(col - 1, 2)
    x = GRID_LEFT + group * (2 * SEAT_W + IN_GAP + AISLE) + k * (SEAT_W + IN_GAP)
    y = GRID_TOP + (row - 1) * ROW_PITCH
    return pygame.Rect(x, y, SEAT_W, SEAT_H)


# 座位各狀態的配色：桌面、桌邊、螢幕外框、螢幕、椅子、椅邊
SEAT_COLORS = {
    "open": ((196, 154, 98), (110, 78, 40), (30, 34, 48), (90, 170, 240), (70, 90, 130), (35, 45, 75)),
    "hover": ((230, 190, 120), (110, 78, 40), (30, 34, 48), (90, 170, 240), (70, 90, 130), (35, 45, 75)),
    "taken": ((96, 82, 70), (55, 45, 38), (20, 22, 30), (50, 60, 80), (60, 62, 72), (60, 62, 72)),
}


def _draw_seat(target, r, state):
    """state：open（空位）/ hover（滑鼠指著的空位）/ taken（已入座）。"""
    desk_c, desk_e, mon_c, scr_c, chair_c, chair_e = SEAT_COLORS[state]
    if state == "hover":
        glow = pygame.Surface((r.w + 20, r.h + 16), pygame.SRCALPHA)
        pygame.draw.rect(glow, (255, 230, 120, 110), glow.get_rect(), border_radius=14)
        target.blit(glow, (r.x - 10, r.y - 8))
    desk = pygame.Rect(r.x, r.y, r.w, 42)
    pygame.draw.rect(target, desk_c, desk, border_radius=7)
    pygame.draw.rect(target, desk_e, desk, 3, border_radius=7)
    mon = pygame.Rect(0, 0, 40, 25)
    mon.midtop = (r.centerx, r.y + 4)
    pygame.draw.rect(target, mon_c, mon, border_radius=3)
    pygame.draw.rect(target, scr_c, mon.inflate(-6, -6), border_radius=2)
    chair = pygame.Rect(0, 0, 40, 19)
    chair.midtop = (r.centerx, r.y + 46)
    pygame.draw.rect(target, chair_c, chair, border_radius=6)
    pygame.draw.rect(target, chair_e, chair, 2, border_radius=6)
    if state != "taken":
        pygame.draw.rect(target, mon_c, (r.centerx - 6, mon.bottom, 12, 4))
        pygame.draw.rect(target, (235, 235, 240), (r.centerx - 18, r.y + 33, 36, 6), border_radius=2)  # 鍵盤
    if state == "hover":
        pygame.draw.rect(target, GOLD, r.inflate(10, 10), 4, border_radius=10)
    if state == "taken":                          # 像素小人（坐在椅子上，頭在桌後露出）
        cx, top = r.centerx, r.y + 27
        skin = (240, 200, 160)
        pygame.draw.rect(target, skin, (cx - 8, top - 12, 16, 14))                   # 頭
        pygame.draw.rect(target, (50, 40, 40), (cx - 8, top - 14, 16, 5))            # 頭髮
        pygame.draw.rect(target, (220, 90, 90), (cx - 12, top + 12, 24, 17))         # 身體
        pygame.draw.rect(target, skin, (cx - 16, top + 15, 5, 10))                   # 手
        pygame.draw.rect(target, skin, (cx + 11, top + 15, 5, 10))
        pygame.draw.rect(target, (35, 35, 35), r, 2, border_radius=7)


def _seat_at(room, pos):
    """滑鼠（虛擬座標）指著哪個空位 (row, col)；不在空位上回傳 None。"""
    for row in range(1, ROWS + 1):
        for col in range(1, COLS + 1):
            if (row, col) not in room["taken"] and _seat_rect(row, col).inflate(10, 10).collidepoint(pos):
                return row, col
    return None


def _draw_seating(target, fonts, room, label, mouse):
    """畫座位表彈窗。room：該扇門的教室題目（eight_queens）；label：門上的名稱（依門的位置，不隨隨機分配改變）。"""
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 170))
    target.blit(shade, (0, 0))
    _panel(target, PANEL, (46, 52, 66, 250), (200, 205, 230), 6, 26)

    title = fonts["big"].render(f"{label} 座位表", FONT_ANTIALIAS, TEXT)
    target.blit(title, (PANEL.left + 50, PANEL.top + 32))

    hover_close = CLOSE_RECT.collidepoint(mouse)
    pygame.draw.rect(target, (200, 70, 70) if hover_close else (140, 50, 50), CLOSE_RECT,
                     border_radius=12)
    pygame.draw.rect(target, TEXT, CLOSE_RECT, 3, border_radius=12)
    c = CLOSE_RECT.inflate(-26, -26)
    pygame.draw.line(target, TEXT, c.topleft, c.bottomright, 6)
    pygame.draw.line(target, TEXT, c.topright, c.bottomleft, 6)

    board = pygame.Rect(0, 0, 900, 72)
    board.midtop = (GRID_LEFT + GRID_W // 2, PANEL.top + 120)
    pygame.draw.rect(target, (120, 85, 50), board.inflate(14, 14), border_radius=8)
    pygame.draw.rect(target, (36, 82, 62), board, border_radius=4)
    bt = fonts["big"].render("黑 板", FONT_ANTIALIAS, (235, 240, 235))
    target.blit(bt, bt.get_rect(center=board.center))

    hover = _seat_at(room, mouse)
    for row in range(1, ROWS + 1):
        lab = fonts["small"].render(f"第{row}排", FONT_ANTIALIAS, HINT)
        target.blit(lab, lab.get_rect(midright=(GRID_LEFT - 24, _seat_rect(row, 1).centery)))
        for col in range(1, COLS + 1):
            if (row, col) in room["taken"]:
                state = "taken"
            else:
                state = "hover" if (row, col) == hover else "open"
            _draw_seat(target, _seat_rect(row, col), state)

    legend = fonts["small"].render("亮色桌椅 = 空位（可點擊）　暗色＋小人 = 已入座　請點選符合規則的座位",
                                   FONT_ANTIALIAS, HINT)
    target.blit(legend, legend.get_rect(midbottom=(PANEL.centerx, PANEL.bottom - 22)))


def _draw_conflict(target, flash):
    """點錯空位的回饋：被點的空位與衝突者之間的紅線＋兩個紅框，CONFLICT_FLASH_MS 內淡出。"""
    k = max(0.0, flash["ms"] / CONFLICT_FLASH_MS)
    a, b = _seat_rect(*flash["seat"]), _seat_rect(*flash["other"])
    layer = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    pygame.draw.line(layer, (255, 50, 50, int(170 * k)), a.center, b.center, 8)
    for r in (a, b):
        pygame.draw.rect(layer, (255, 50, 50, int(230 * k)), r.inflate(14, 14), 6, border_radius=10)
    target.blit(layer, (0, 0))


def _exclude_hint(rooms, open_room):
    """剩 15 秒的助教提示：回傳 (提示文字, 要排除的門索引或 None)。
    開著干擾教室 → 排除這間；開著正確教室 → 不排除；在走廊 → 隨機排除一間干擾教室。"""
    if open_room is not None:
        if rooms[open_room]["correct"] is not None:
            return TA_HINT_CORRECT_TEXT, None
        return TA_HINT_EXCLUDE_TEXT, open_room
    return TA_HINT_EXCLUDE_TEXT, random.choice([i for i, r in enumerate(rooms) if r["correct"] is None])


_ta_cache = {}


def _ta_portrait(size=None):
    """助教頭像：從全畫面立繪裁出人物再等比縮放進 size（預設 TA_RECT 大小）；找不到素材回傳 None。"""
    size = tuple(size or TA_RECT.size)
    if size not in _ta_cache:
        img = _load_img("char", TA_IMG)
        if img is not None:
            img = img.subsurface(img.get_bounding_rect()).copy()
            scale = min(size[0] / img.get_width(), size[1] / img.get_height())
            img = pygame.transform.smoothscale(
                img, (max(1, int(img.get_width() * scale)), max(1, int(img.get_height() * scale))))
        _ta_cache[size] = img
    return _ta_cache[size]


def _draw_ta_portrait(target, font, ta_rect):
    img = _ta_portrait(ta_rect.size)
    if img is not None:
        target.blit(img, img.get_rect(midbottom=ta_rect.midbottom))
    else:
        pygame.draw.circle(target, (240, 200, 160), ta_rect.center, min(ta_rect.size) // 2 - 10)
        lab = font.render("助教", FONT_ANTIALIAS, INK)
        target.blit(lab, lab.get_rect(center=ta_rect.center))


def _wrap_words(text, font, max_w):
    """換行時盡量不把英文、程式碼（連續的非空白 ASCII 字元）從中間切開；中文照字換行。
    單一個英文字比整行還寬時才退回逐字切。"""
    import re
    lines, cur = [], ""
    for tok in re.findall(r"[!-~]+|\s|.", text):
        if cur and font.size(cur + tok)[0] > max_w:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
        else:
            cur += tok
        while font.size(cur)[0] > max_w:              # 太長的英文字：逐字切
            cut = max(1, len(_wrap(cur, font, max_w)[0]))
            lines.append(cur[:cut])
            cur = cur[cut:]
    if cur:
        lines.append(cur)
    return lines


def _ta_bubble_rect(font, text, ta_rect=TA_RECT, bubble=TA_BUBBLE):
    """氣泡寬度與右下角位置照 bubble，高度隨文字行數增加（往上長），最少 bubble.h。"""
    lines = _wrap_words(text, font, bubble.w - 40)
    h = max(bubble.h, 12 + font.get_linesize() + 4 + len(lines) * (font.get_linesize() + 2) + 18)
    r = pygame.Rect(0, 0, bubble.w, h)
    r.bottomright = bubble.bottomright
    return r, lines


def _draw_ta_hint(target, font, text, ms, ta_rect=TA_RECT, bubble=TA_BUBBLE):
    """助教頭像＋對話氣泡（預設在右下角）；ms 為剩餘顯示時間，最後 0.5 秒淡出。"""
    alpha = min(255, int(255 * ms / 500))
    br, lines = _ta_bubble_rect(font, text, ta_rect, bubble)
    area = br.union(ta_rect).inflate(8, 8)               # 只開氣泡＋頭像這麼大的圖層（每幀都要畫，省一點）
    layer = pygame.Surface(area.size, pygame.SRCALPHA)
    br, ta_rect = br.move(-area.x, -area.y), ta_rect.move(-area.x, -area.y)
    _draw_ta_portrait(layer, font, ta_rect)
    pygame.draw.rect(layer, PAPER, br, border_radius=18)
    pygame.draw.rect(layer, INK, br, 4, border_radius=18)
    tail = [(br.right - 110, br.bottom - 2), (br.right - 60, br.bottom - 2),
            (ta_rect.centerx, ta_rect.top + 12)]
    pygame.draw.polygon(layer, PAPER, tail)
    pygame.draw.lines(layer, INK, False, tail, 4)
    name = font.render("助教", FONT_ANTIALIAS, ORANGE)
    layer.blit(name, (br.left + 20, br.top + 12))
    y = br.top + 12 + font.get_linesize() + 4
    for ln in lines:
        layer.blit(font.render(ln, FONT_ANTIALIAS, INK), (br.left + 20, y))
        y += font.get_linesize() + 2
    layer.set_alpha(alpha)
    target.blit(layer, area)


def _draw_excluded(target, font, door):
    """被助教排除的門：灰暗遮罩＋紅色 X＋「已排除」。"""
    shade = pygame.Surface(door.size, pygame.SRCALPHA)
    shade.fill((20, 20, 25, 150))
    target.blit(shade, door.topleft)
    x = door.inflate(-60, -int(door.h * 0.35))
    x.w = x.h = min(x.w, x.h)
    x.center = door.center
    for p, q in ((x.topleft, x.bottomright), (x.topright, x.bottomleft)):
        pygame.draw.line(target, (120, 0, 0), p, q, 26)
        pygame.draw.line(target, (235, 40, 40), p, q, 16)
    t = font.render("已排除", FONT_ANTIALIAS, TEXT)
    tr = t.get_rect(center=(door.centerx, x.bottom + 50))
    _panel(target, tr.inflate(30, 12), (160, 30, 30, 220), (255, 200, 200), 2, 10)
    target.blit(t, tr)


# ---------------- 階段一：找教室 ----------------
def run_find_room():
    """成功找到座位回傳 True；時間到回傳 False。"""
    frame = _Frame()
    clock = pygame.time.Clock()
    fonts = {"big": _make_font(48), "small": _make_font(32)}
    bg = _load_bg(BG_FIND_ROOM)
    door_idle = _load_img("obj", DOOR_IDLE)
    door_sel = _load_img("obj", DOOR_SELECT) or door_idle
    if door_idle is not None:
        door_idle = _scaled_to_height(door_idle, DOOR_H)
        door_sel = _scaled_to_height(door_sel, DOOR_H)
    door_w = door_idle.get_width() if door_idle else 250
    gap = 150
    total = 3 * door_w + 2 * gap
    left = (SCREEN_W - total) // 2
    doors = [pygame.Rect(left + i * (door_w + gap), 250, door_w, DOOR_H) for i in range(3)]

    remaining_ms = FIND_ROOM_SEC * 1000
    rooms = generate_rooms()              # 每次進入（含失敗重來）都重新產生三間教室，由左至右對應三扇門
    open_room = None
    rules_open = False
    toast, toast_ms = "", 0
    mouse = (0, 0)
    tick = {}
    # 以下狀態都是這次進關的區域變數：失敗重來會重新呼叫 run_find_room，自然全部歸零
    flash = None                          # 點錯空位的衝突回饋 {"room", "seat", "other", "ms"}
    ta_text, ta_ms = "", 0                # 目前顯示中的助教提示
    ta_fired = set()                      # 已觸發過的提示秒數
    excluded = None                       # 被助教排除的干擾教室（門的索引）

    music.play("tension")
    pygame.key.stop_text_input()
    pygame.event.clear()
    clock.tick()

    while True:
        dt = clock.tick(60)
        remaining_ms -= dt
        toast_ms = max(0, toast_ms - dt)
        ta_ms = max(0, ta_ms - dt)
        if flash:
            flash["ms"] -= dt
            if flash["ms"] <= 0 or flash["room"] != open_room:
                flash = None
        if remaining_ms <= 0:
            _show_tle(bg)
            return False
        _tick_sound(tick, remaining_ms)
        for sec, text in ((TA_HINT_RECALL_SEC, TA_HINT_RECALL_TEXT), (TA_HINT_EXCLUDE_SEC, TA_HINT_EXCLUDE_TEXT)):
            if remaining_ms <= sec * 1000 and sec not in ta_fired:
                ta_fired.add(sec)
                if sec == TA_HINT_EXCLUDE_SEC:
                    text, excluded = _exclude_hint(rooms, open_room)
                ta_text, ta_ms = text, TA_HINT_MS
                sfx.play("paper")

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
            elif rules_open:                         # 規則視窗開著：只處理關閉，倒數與座位表狀態都照舊
                if _is_close_event(event):
                    rules_open = False
                    sfx.play("paper")
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE and open_room is not None:
                open_room = None
                sfx.play("cancel")
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                vpos = screen_to_virtual(event.pos)
                if vpos is None:
                    continue
                mouse = vpos
                if RULES_BTN.collidepoint(mouse):
                    rules_open = True
                    sfx.play("paper")
                elif open_room is None:
                    for i, d in enumerate(doors):
                        if d.collidepoint(mouse):
                            open_room = i
                            sfx.play("door")
                            break
                elif CLOSE_RECT.collidepoint(mouse):
                    open_room = None
                    sfx.play("cancel")
                elif (seat := _seat_at(rooms[open_room], mouse)) is not None:
                    if seat == rooms[open_room]["correct"]:
                        sfx.play("success")
                        return True
                    sfx.play("buzz")
                    hit = nearest_conflict(seat, rooms[open_room]["taken"])
                    if hit:
                        flash = {"room": open_room, "seat": seat, "other": hit[0], "ms": CONFLICT_FLASH_MS}
                    toast = WRONG_SEAT_TEXT
                    toast_ms = 1800
                    if SEAT_PENALTY_SEC:
                        remaining_ms -= SEAT_PENALTY_SEC * 1000
                        toast += f"（-{SEAT_PENALTY_SEC} 秒）"

        target = frame.begin()
        target.blit(bg, (0, 0))
        for i, d in enumerate(doors):
            hov = open_room is None and not rules_open and d.collidepoint(mouse)
            img = door_sel if hov else door_idle
            if img is not None:
                target.blit(img, img.get_rect(center=d.center) if hov else d.topleft)
            else:
                pygame.draw.rect(target, GOLD if hov else (150, 110, 70), d, border_radius=10)
            lab = fonts["big"].render(DOOR_NAMES[i], FONT_ANTIALIAS, GOLD if hov else TEXT)
            lr = lab.get_rect(midtop=(d.centerx, d.bottom + 16))
            _panel(target, lr.inflate(30, 12), (0, 0, 0, 160), (180, 180, 255), 2, 10)
            target.blit(lab, lr)
            if i == excluded:
                _draw_excluded(target, fonts["big"], d)
        hint = fonts["small"].render("點擊門查看座位表，找到自己的座位", FONT_ANTIALIAS, TEXT)
        hr = hint.get_rect(midtop=(SCREEN_W // 2, 40))
        _panel(target, hr.inflate(40, 20), (0, 0, 0, 150), (180, 180, 255), 3, 12)
        target.blit(hint, hr)

        if open_room is not None:
            label = DOOR_NAMES[open_room] + ("（已排除）" if open_room == excluded else "")
            _draw_seating(target, fonts, rooms[open_room], label, mouse)
            if flash:
                _draw_conflict(target, flash)
        hov_rules = RULES_BTN.collidepoint(mouse) and not rules_open
        _panel(target, RULES_BTN, (245, 232, 196, 245), GOLD if hov_rules else INK, 5, 14)
        rt = fonts["small"].render(RULES_BTN_LABEL, FONT_ANTIALIAS, INK)
        target.blit(rt, rt.get_rect(center=RULES_BTN.center))
        _draw_timer(target, fonts["big"], remaining_ms, "找教室")
        if toast_ms:
            t = fonts["big"].render(toast, FONT_ANTIALIAS, WARN)
            tr = t.get_rect(center=(SCREEN_W // 2, SCREEN_H - 70))
            _panel(target, tr.inflate(50, 24), (0, 0, 0, 210), WARN, 3, 12)
            target.blit(t, tr)
        if rules_open:
            _draw_doc_view(target, fonts, RULES_TITLE, RULES_TEXT, "點擊任意處或按空白鍵關閉")
            _draw_timer(target, fonts["big"], remaining_ms, "找教室")
        if ta_ms:
            _draw_ta_hint(target, fonts["small"], ta_text, ta_ms)
        frame.end()


# ---------------- 紙條 ----------------
# 紙條約 2/3 處有一道摺痕。左上寫著 OJ 帳號；密碼的每一位數字是一個 7 段顯示格，
# 筆畫拆成兩半：一半畫在摺痕右邊，另一半以摺痕為軸「鏡像」畫在左邊。
# 沿摺痕對折（或按紙條下方的「對折」）時兩半疊在一起，才看得出完整的數字。
# 拆法由 _split_digit 依當局密碼自動產生；密碼越長，每格畫得越窄（兩半加起來要塞得進紙條）。
CW, CH, PITCH, FIRST_OFFSET, STROKE = 44, 150, 66, 34, 9
NOTE_PW_LEFT = 230            # 摺痕左邊的鏡像筆畫最多畫到這裡（不壓到「密碼」兩個字）
_H = CH / 2
# 7 段顯示的線段（格內座標）：("h", x1, x2, y) 水平；("v", x, y1, y2) 垂直
_SEGMENTS = {
    "a": ("h", 0, CW, 0), "b": ("v", CW, 0, _H), "c": ("v", CW, _H, CH), "d": ("h", 0, CW, CH),
    "e": ("v", 0, _H, CH), "f": ("v", 0, 0, _H), "g": ("h", 0, CW, _H),
}
_DIGIT_SEGS = {
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
    "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg",
    # 密碼用得到的英文字（7 段顯示的寫法；大小寫照顯示出來的樣子）
    "A": "abcefg", "b": "cdefg", "C": "adef", "d": "bcdeg", "E": "adefg", "F": "aefg",
    "H": "bcefg", "J": "bcde", "L": "def", "P": "abefg", "U": "bcdef", "n": "ceg", "r": "eg", "t": "defg",
}
_creds = {}


def new_oj_credentials(rng=random):
    """重新產生這一局的 OJ 帳密（紙條、登入判定、OJ 右上角與 Status 的 Username 都讀這一組），回傳 (帳號, 密碼)。"""
    user = f"{OJ_USER_PREFIX}{rng.randint(0, 999):03d}"
    from scenes.nthu_oj import is_sqli      # 延後 import：nthu_oj 也 import 本模組
    while True:                             # 密碼不能剛好被當成 SQL Injection（不然照紙條輸入反而登不進去）
        n = rng.randint(*OJ_PW_LEN)
        pw = [rng.choice(OJ_PW_DIGITS), rng.choice(OJ_PW_LETTERS)] + [rng.choice(OJ_PW_CHARS) for _ in range(n - 2)]
        rng.shuffle(pw)
        pw = "".join(pw)
        if not is_sqli(pw):
            break
    _creds.update(user=user, pw=pw)
    _note_cache.clear()                     # 紙條要照新密碼重畫
    print(f"[exam_scene] 這一局的 OJ 帳密：{_creds['user']} / {_creds['pw']}")
    return _creds["user"], _creds["pw"]


def oj_credentials():
    """目前這一局的 (帳號, 密碼)；還沒產生過就先產生一組。"""
    if not _creds:
        new_oj_credentials()
    return _creds["user"], _creds["pw"]
NOTE_FOLD_MS = 450
NOTE_FOLD_BTN = pygame.Rect(0, 0, 260, 70)
NOTE_FOLD_BTN.midtop = (SCREEN_W // 2, NOTE_RECT.bottom + 24)
# 對折按鈕的解鎖節奏（從進入 OJ 階段起算；對話中單獨看紙條則從打開紙條起算）
NOTE_FOLD_HINT_MS = 15_000          # 15 秒後：只出現文字提示
NOTE_FOLD_UNLOCK_MS = 30_000        # 30 秒後：才出現可以按的「對折」按鈕（F 鍵也是這時才有用）
NOTE_FOLD_HINT_TEXT = "中間摺痕好像可以摺起來?"


def _split_digit(digit, k):
    """第 k 位數字的筆畫拆成 (摺痕右邊, 摺痕左邊) 兩半；兩半都至少有一筆，奇偶位交錯拆法。"""
    segs = _DIGIT_SEGS[digit]
    return segs[k % 2::2], segs[1 - k % 2::2]


def _stroke_rect(seg, ox, oy, fold_x, mirror, cw=CW):
    kind = seg[0]
    if kind == "h":
        _, x1, x2, y = seg
        x2 = x2 * cw // CW
        xa, xb, ya, yb = ox + x1, ox + x2, oy + y, oy + y
    else:
        _, x, y1, y2 = seg
        x = x * cw // CW
        xa, xb, ya, yb = ox + x, ox + x, oy + y1, oy + y2
    h = STROKE // 2
    r = pygame.Rect(min(xa, xb) - h, min(ya, yb) - h, abs(xb - xa) + STROKE, abs(yb - ya) + STROKE)
    if mirror:                                   # 以摺痕為軸左右翻轉：整個矩形翻過去（左右緣對調），對折時剛好疊回原位
        r.x = 2 * fold_x - r.right
    return r


_note_cache = {}
NOTE_PW_SIZE = 96             # 對折後密碼的字級（點陣字用 16 的倍數最清楚）


def _draw_pw_text(target, pw, area):
    """在 area 裡由左而右畫密碼：等寬格子、粗體（往右多描 3px）、橘色；太長就縮小字級。"""
    size = NOTE_PW_SIZE
    while size > 32:
        font = _make_font(size)
        cell = max(font.size(c)[0] for c in pw) + size // 8
        if cell * len(pw) <= area.w:
            break
        size -= 16
    for k, c in enumerate(pw):
        g = font.render(c, FONT_ANTIALIAS, ORANGE)
        r = g.get_rect(center=(area.x + k * cell + cell // 2, area.centery))
        target.blit(g, r)
        target.blit(g, r.move(3, 0))


def _build_note():
    """預先畫好紙條：{"full": 整張, "fold_x": 摺痕位置, "folded": 對折後的樣子}。"""
    if _note_cache:
        return _note_cache
    user, pw = oj_credentials()
    local = pygame.Rect(0, 0, *NOTE_RECT.size)
    digits = 0 < len(pw) and all(c in _DIGIT_SEGS for c in pw)
    # 每格間距：兩半（右邊正的、左邊鏡像）加起來要塞進「密碼」字樣到紙條右緣之間
    pitch = min(PITCH, ((local.w - 40 - NOTE_PW_LEFT) // 2 - FIRST_OFFSET) // max(1, len(pw)))
    cw = pitch - (PITCH - CW)
    span = FIRST_OFFSET + len(pw) * pitch
    fold_x = local.w - 40 - span if digits else local.w * 2 // 3

    paper = pygame.Surface(local.size, pygame.SRCALPHA)
    pygame.draw.rect(paper, PAPER, local, border_radius=10)
    rng = random.Random(7)
    for _ in range(260):                                          # 紙張雜點質感
        x, y = rng.randrange(local.w), rng.randrange(local.h)
        v = rng.randint(-14, 8)
        pygame.draw.circle(paper, (PAPER[0] + v, PAPER[1] + v, PAPER[2] + v), (x, y), rng.randint(1, 2))
    for y in range(40, local.h, 44):                              # 淡淡的橫線
        pygame.draw.line(paper, (228, 214, 176), (20, y), (local.w - 20, y), 1)

    s = paper.copy()
    for i in range(36):                                           # 摺痕兩側陰影漸層
        a = int(46 * (1 - i / 36))
        sh = pygame.Surface((1, local.h), pygame.SRCALPHA)
        sh.fill((90, 60, 20, a))
        s.blit(sh, (fold_x + i, 0))
        s.blit(sh, (fold_x - i - 1, 0))
    y = 14
    while y < local.h - 14:                                       # 摺痕虛線
        pygame.draw.line(s, (130, 100, 70), (fold_x, y), (fold_x, min(y + 16, local.h - 14)), 3)
        y += 28

    ink = (20, 20, 20)
    f64, f48 = _make_font(64), _make_font(48)
    s.blit(f48.render("NTHU OJ", FONT_ANTIALIAS, (90, 70, 50)), (56, 40))
    s.blit(f64.render(f"帳號 {user}", FONT_ANTIALIAS, ink), (56, 120))
    pw_label = f64.render("密碼", FONT_ANTIALIAS, ink)
    oy = 250
    s.blit(pw_label, pw_label.get_rect(midleft=(56, oy + CH // 2)))
    right = pygame.Surface(local.size, pygame.SRCALPHA)           # 只有摺痕右邊的筆畫（對折時透出來）
    if digits:
        for k, d in enumerate(pw):
            ox = fold_x + FIRST_OFFSET + k * pitch
            r_segs, l_segs = _split_digit(d, k)
            for name in r_segs:
                pygame.draw.rect(right, ORANGE, _stroke_rect(_SEGMENTS[name], ox, oy, fold_x, False, cw))
            for name in l_segs:
                pygame.draw.rect(s, ORANGE, _stroke_rect(_SEGMENTS[name], ox, oy, fold_x, True, cw))
        s.blit(right, (0, 0))
    else:
        t = f64.render(pw, FONT_ANTIALIAS, ORANGE)
        s.blit(t, t.get_rect(midleft=(pw_label.get_rect().w + 90, oy + CH // 2)))
    pygame.draw.rect(s, (150, 120, 80), local, 5, border_radius=10)

    # 對折後：兩半筆畫疊成完整的字。直接重畫一張正向的紙（文字不鏡像），
    # 密碼改用放大的等寬點陣字、粗體、統一顏色，每個字放在固定寬的格子裡，一眼就看得清楚
    folded = paper.subsurface((0, 0, fold_x, local.h)).copy()
    folded.blit(f48.render("NTHU OJ", FONT_ANTIALIAS, (90, 70, 50)), (56, 40))
    folded.blit(f64.render(f"帳號 {user}", FONT_ANTIALIAS, ink), (56, 120))
    label_r = pw_label.get_rect(midleft=(56, oy + CH // 2))
    folded.blit(pw_label, label_r)
    _draw_pw_text(folded, pw, pygame.Rect(label_r.right + 36, oy, fold_x - 40 - label_r.right - 36, CH))
    pygame.draw.rect(folded, (150, 120, 80), folded.get_rect(), 5, border_radius=10)

    _note_cache.update(full=s, fold_x=fold_x, folded=folded,
                       front=s.subsurface((0, 0, fold_x, local.h)).copy(),
                       rest=s.subsurface((fold_x, 0, local.w - fold_x, local.h)).copy())
    return _note_cache


class _NoteView:
    """紙條彈窗：點「對折／攤開」切換（有翻頁動畫），點其他地方或按空白／Esc／Enter 收起。

    對折按鈕不是一開始就有：elapsed_ms() 到 NOTE_FOLD_HINT_MS 先出現文字提示，
    到 NOTE_FOLD_UNLOCK_MS 才出現按鈕。elapsed_ms 不給時，從打開紙條起算。
    """

    def __init__(self, elapsed_ms=None):
        self.folded = False
        self.t = 0.0                       # 0 = 攤開，1 = 對折完成
        self.own_ms = 0
        self.elapsed_ms = elapsed_ms or (lambda: self.own_ms)

    def can_fold(self):
        return self.elapsed_ms() >= NOTE_FOLD_UNLOCK_MS

    def update(self, dt):
        self.own_ms += dt
        goal = 1.0 if self.folded else 0.0
        step = dt / NOTE_FOLD_MS
        self.t = min(goal, self.t + step) if self.t < goal else max(goal, self.t - step)

    def handle(self, event):
        """回傳 True 表示紙條要收起。"""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = screen_to_virtual(event.pos)
            if pos is not None and self.can_fold() and NOTE_FOLD_BTN.collidepoint(pos):
                self.folded = not self.folded
                sfx.play("paper")
                return False
        if (event.type == pygame.KEYDOWN and event.key == pygame.K_f) or \
                (event.type == pygame.TEXTINPUT and event.text in ("f", "F")):
            if event.type == pygame.KEYDOWN and self.can_fold():
                self.folded = not self.folded
                sfx.play("paper")
            return False
        return _is_close_event(event)

    def draw(self, target, font, mouse=(0, 0)):
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        target.blit(shade, (0, 0))
        n = _build_note()
        fx, h = n["fold_x"], NOTE_RECT.h
        t = 1 - (1 - self.t) ** 2 if self.folded else self.t ** 0.5        # 緩動
        # 對折後的寬度是 fold_x，整體往右平移讓結果置中
        dx = int((SCREEN_W // 2 - (NOTE_RECT.x + fx + fx // 2)) * t)
        x0, y0 = NOTE_RECT.x + dx, NOTE_RECT.y
        target.blit(n["rest"], (x0 + fx, y0))
        if t < 0.5:                                       # 左半張往摺痕收窄（正面）
            w = max(1, int(fx * (1 - 2 * t)))
            target.blit(pygame.transform.scale(n["front"], (w, h)), (x0 + fx - w, y0))
        else:                                             # 翻過摺痕後展開（背面）
            w = max(1, int(fx * (2 * t - 1)))
            target.blit(pygame.transform.scale(n["folded"], (w, h)), (x0 + fx, y0))
        ms = self.elapsed_ms()
        if ms >= NOTE_FOLD_UNLOCK_MS:
            hov = NOTE_FOLD_BTN.collidepoint(mouse)
            _panel(target, NOTE_FOLD_BTN, (245, 232, 196, 250), GOLD if hov else INK, 4, 14)
            lab = font.render("攤開 (F)" if self.folded else "沿摺痕對折 (F)", FONT_ANTIALIAS, INK)
            target.blit(lab, lab.get_rect(center=NOTE_FOLD_BTN.center))
        elif ms >= NOTE_FOLD_HINT_MS:
            tip = font.render(NOTE_FOLD_HINT_TEXT, FONT_ANTIALIAS, (255, 236, 170))
            target.blit(tip, tip.get_rect(center=NOTE_FOLD_BTN.center))
        hint = font.render("點擊其他地方或按空白鍵收起", FONT_ANTIALIAS, HINT)
        target.blit(hint, hint.get_rect(midtop=(SCREEN_W // 2, NOTE_FOLD_BTN.bottom + 18)))


def _is_close_event(event):
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        return screen_to_virtual(event.pos) is not None
    return (
        (event.type == pygame.KEYDOWN
            and event.key in (pygame.K_SPACE, pygame.K_ESCAPE, pygame.K_RETURN))
        or (event.type == pygame.TEXTINPUT and event.text == " ")
    )


def show_note():
    """獨立顯示紙條（對話事件用，不計時），蓋在目前畫面上，關閉後返回。"""
    backdrop = get_virtual_snapshot()
    frame = _Frame()
    font = _make_font(32)
    clock = pygame.time.Clock()
    view = _NoteView()
    mouse = (0, 0)
    pygame.event.clear()
    sfx.play("paper")
    while True:
        view.update(clock.tick(60))
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            if handle_window_event(event):
                continue
            if event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
            elif view.handle(event):
                sfx.play("paper")
                return
        target = frame.begin()
        target.blit(backdrop, (0, 0))
        view.draw(target, font, mouse)
        frame.end()


# ---------------- 閱讀視窗（座位規則） ----------------
def _draw_doc_view(target, fonts, title, text, footer, image=None):
    """閱讀視窗。image：選用的 Surface，會等比縮放置中顯示在標題下方、說明文字上方。"""
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 170))
    target.blit(shade, (0, 0))
    r = pygame.Rect(0, 0, 1400, 900) if image is not None else pygame.Rect(0, 0, 1100, 720)
    r.center = (SCREEN_W // 2, SCREEN_H // 2)
    pygame.draw.rect(target, PAPER, r, border_radius=12)
    pygame.draw.rect(target, INK, r, 6, border_radius=12)
    xr = pygame.Rect(0, 0, 56, 56)                       # 右上角關閉按鈕（點視窗任意處也可關閉）
    xr.topright = (r.right - 20, r.top + 20)
    pygame.draw.rect(target, (170, 60, 60), xr, border_radius=10)
    xc = xr.inflate(-24, -24)
    pygame.draw.line(target, TEXT, xc.topleft, xc.bottomright, 5)
    pygame.draw.line(target, TEXT, xc.topright, xc.bottomleft, 5)
    tt = fonts["big"].render(title, FONT_ANTIALIAS, INK)
    target.blit(tt, tt.get_rect(midtop=(r.centerx, r.top + 50)))
    pygame.draw.line(target, INK, (r.left + 80, r.top + 125), (r.right - 80, r.top + 125), 3)
    y = r.top + 165
    if image is not None:
        box = pygame.Rect(r.left + 60, r.top + 145, r.width - 120, r.height - 145 - 170)
        scale = min(box.w / image.get_width(), box.h / image.get_height())
        img = pygame.transform.smoothscale(
            image, (max(1, int(image.get_width() * scale)), max(1, int(image.get_height() * scale))))
        ir = img.get_rect(center=box.center)
        target.blit(img, ir)
        pygame.draw.rect(target, INK, ir.inflate(8, 8), 4)
        y = box.bottom + 24
    for ln in _wrap(text, fonts["small"], r.width - 160):
        if ln:
            target.blit(fonts["small"].render(ln, FONT_ANTIALIAS, INK), (r.left + 80, y))
        y += fonts["small"].get_linesize() + 14
    ft = fonts["small"].render(footer, FONT_ANTIALIAS, (130, 110, 90))
    target.blit(ft, ft.get_rect(midbottom=(r.centerx, r.bottom - 30)))


_doc_image_cache = []


def _load_doc_image():
    """載入文件圖片（自動比對 .png / .jpg / .jpeg）；找不到回傳 None。"""
    if _doc_image_cache:
        return _doc_image_cache[0]
    img = None
    for ext in (".png", ".PNG", ".jpg", ".JPG", ".jpeg"):
        p = ASSET_DIR / "obj" / (DOC_IMAGE + ext)
        if p.exists():
            try:
                img = pygame.image.load(str(p)).convert_alpha()      # 保留透明通道
            except pygame.error:
                img = None
            break
    if img is None:
        print(f"[exam_scene] 找不到文件圖片：{ASSET_DIR / 'obj' / DOC_IMAGE}.*")
    _doc_image_cache.append(img)
    return img


# ---------------- 階段三：NTHU OJ ----------------
def run_computer():
    """NTHU OJ 解謎：登入 → 選題 → 修 bug → All Accepted 回傳 True；時間到回傳 False。（scenes/nthu_oj.py）"""
    from scenes.nthu_oj import run_oj
    return run_oj()


# ---------------- 獲得道具 ----------------
def show_item_acquired():
    """獲得地圖：螢幕中央直接顯示 obj_map 大圖（無視窗、標題、文字）。
    點圖片以外的遮罩區、右上角 [X]、或按 Esc / 空白 / Enter 關閉；關閉後才返回。"""
    backdrop = get_virtual_snapshot()
    frame = _Frame()
    clock = pygame.time.Clock()

    img = _load_doc_image()
    if img is not None:                                   # 等比縮放到畫面內（保留邊距）
        scale = min((SCREEN_W - 160) / img.get_width(), (SCREEN_H - 160) / img.get_height())
        img = pygame.transform.smoothscale(
            img, (max(1, int(img.get_width() * scale)), max(1, int(img.get_height() * scale))))
        img_rect = img.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2))
    else:
        img_rect = pygame.Rect(0, 0, 0, 0)
    xr = pygame.Rect(0, 0, 56, 56)                        # 圖片右上角的關閉 [X]
    xr.center = (img_rect.right - 10, img_rect.top + 10) if img else (SCREEN_W - 60, 60)
    xr.clamp_ip(pygame.Rect(0, 0, SCREEN_W, SCREEN_H))
    mouse = (0, 0)

    pygame.key.stop_text_input()
    pygame.event.clear()
    sfx.play("catch")
    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos is None:
                    continue
                if xr.collidepoint(pos) or not img_rect.collidepoint(pos):
                    sfx.play("paper")
                    return
            elif event.type == pygame.KEYDOWN and event.key in (
                    pygame.K_ESCAPE, pygame.K_SPACE, pygame.K_RETURN):
                sfx.play("paper")
                return
        target = frame.begin()
        target.blit(backdrop, (0, 0))
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        target.blit(shade, (0, 0))
        if img is not None:
            target.blit(img, img_rect)
        hov = xr.collidepoint(mouse)
        pygame.draw.rect(target, (220, 80, 80) if hov else (170, 60, 60), xr, border_radius=10)
        pygame.draw.rect(target, TEXT, xr, 3, border_radius=10)
        xc = xr.inflate(-24, -24)
        pygame.draw.line(target, TEXT, xc.topleft, xc.bottomright, 5)
        pygame.draw.line(target, TEXT, xc.topright, xc.bottomleft, 5)
        frame.end()


# ---------------- 整章 ----------------
def _wait_retry(bg, label):
    """失敗對話結束後：顯示背景與一顆按鈕，等玩家點擊（或按 Enter / 空白）才返回。"""
    frame = _Frame()
    clock = pygame.time.Clock()
    font = _make_font(48)
    btn = pygame.Rect(0, 0, 520, 130)
    btn.center = (SCREEN_W // 2, SCREEN_H // 2)
    mouse = (0, 0)
    music.play("none")
    pygame.key.stop_text_input()
    pygame.event.clear()
    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos is not None and btn.collidepoint(pos):
                    sfx.play("pickup")
                    return
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_SPACE):
                sfx.play("pickup")
                return
        target = frame.begin()
        target.blit(bg, (0, 0))
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 120))
        target.blit(shade, (0, 0))
        hov = btn.collidepoint(mouse)
        _panel(target, btn, (60, 90, 160, 245) if not hov else (90, 125, 205, 250),
               GOLD if hov else TEXT, 6, 24)
        t = font.render(label, FONT_ANTIALIAS, TEXT)
        target.blit(t, t.get_rect(center=btn.center))
        frame.end()


def play_exam_chapter(fails=0, on_fail=None):
    """機考整章：找教室 → 紙條 → NTHU OJ。未達失敗上限時可按鈕重來（OJ 失敗回到拿到紙條處）。
    fails：這一輪之前已累計的失敗次數（從存檔繼續時帶入）；每失敗一次會呼叫 on_fail(累計次數)。
    累計失敗達 TLE_ENDING_FAILS 次 → 不再重來，回傳 None（由 main.py 播 TLE 結局）。
    過關回傳獲得的道具 dict。
    TLE 大字只在最後一次（這次超時就進 TLE 結局）才出現；前面幾次超時只響音效，直接出現重來按鈕。"""
    global _tle_text

    def fail(bg_name, retry_label):
        """記一次失敗；達上限回傳 True（進 TLE 結局），否則直接等玩家按重來。"""
        nonlocal fails
        fails += 1
        if on_fail:
            on_fail(fails)
        if fails >= TLE_ENDING_FAILS:
            return True
        _wait_retry(_load_bg(bg_name), retry_label)
        return False

    while True:
        # ---- 階段一：找教室 ----
        _tle_text = fails + 1 >= TLE_ENDING_FAILS
        play_dialogue("puzzle_find_room")
        if not run_find_room():
            if fail(BG_FIND_ROOM, "重新找教室"):
                return None
            continue
        # ---- 階段三：紙條 + NTHU OJ；失敗只回到拿到紙條處 ----
        while True:
            new_oj_credentials()                    # 每次拿到紙條（含重來）都是新的一組帳密
            play_dialogue("puzzle_find_room_correct", events={"show_note": show_note})
            _tle_text = fails + 1 >= TLE_ENDING_FAILS
            if run_computer():
                play_dialogue("puzzle_succeed")
                run_euler_map()        # 舊紙地圖一筆畫解謎，答對（成功湖）才接後面劇情
                return {"name": DOC_NAME, "text": DOC_TEXT}
            if fail(BG_COMPUTER, "重新解謎"):      # 超時
                return None


if __name__ == "__main__":
    init_display("Exam Test")
    play_exam_chapter()
    pygame.quit()
