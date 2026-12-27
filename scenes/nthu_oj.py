"""上機考第三階段：遊戲內的仿 NTHU Online Judge（acm.cs.nthu.edu.tw）網頁。

OJ 是桌面上一個非全螢幕的瀏覽器視窗（WIN_W x WIN_H），按住頂部分頁列、網址列兩旁或導覽列空白處可以拖曳；
網址列可以點下去輸入，按 Enter 前往：網域不是 OJ_HOST → 解鎖成就 cheat_attempt「作弊未遂」，不會真的離開 OJ；
Esc 或點別的地方取消輸入。
分頁列的「+」開一個新分頁：只有一個搜尋框（就是網址列），輸入含 google、claude、chatgpt 等搜尋／AI 關鍵字
（SEARCH_CHEAT_WORDS，不分大小寫、部分比對）按 Enter → 跳警告、關掉新分頁切回 OJ，解鎖「作弊未遂」；
其他文字只會顯示「無法連線／考場網路已封鎖」。點 OJ 分頁切回去，點新分頁的 × 關掉；OJ 的作答狀態都不受影響。
視窗後面的桌面藏著一張盯著你看的助教。拖開視窗、露出助教超過 REVEAL_RATIO → Jump Scare，
並解鎖成就 focus_on_exam「好好寫上機考」（每次進關最多嚇一次；嚇完助教就離開桌面）。
成就只會解鎖一次，但已經解鎖過時再觸發彩蛋，還是會再跳一次通知。
視窗右上角的「－」最小化：視窗縮到工作列，整個桌面露出來 → 同樣觸發 Jump Scare 與「好好寫上機考」；
點工作列的「NTHU Online Judge」叫回來（視窗開著時點它也會最小化，跟 Windows 一樣）。
桌面圖示可以點開（跳出假的小視窗）；把 OJ 視窗拖到「資源回收筒」上放開 → 視窗被吸進回收筒再還原，
並解鎖成就 exam_trash「上機考垃圾」（只解鎖一次）。

流程（全部在同一個倒數 COMPUTER_SEC 內）：
    Login   → 輸入紙條上的帳密（每一局隨機產生，exam_scene.oj_credentials()）
              帳號或密碼含 SQL Injection 字串 → 解鎖成就 good_hacker「我們是好駭客」（只有成就通知），不放行
    Contest → 混了幾個作業，只有這次抽到的題目（oj_judge.PROBLEMS 隨機一題）是目標；點其他的會被吐槽
    Submit  → 淡黃色程式碼編輯框，預設程式（題目的 buggy_code）有 1～2 個 bug，可直接用鍵盤修改
    Status  → 送出後新增一筆紀錄：Judging... → 判題結果（真的跑 10 筆測資）
              All Accepted → 停約 1 秒後回傳 True（exam_scene 接過關劇情）
              其他 → 紅底，按「回到 Submit Code 繼續修改」再改；送錯不算失敗
    TA 提示 → 剩 210 / 120 / 45 秒各跳一次（輕 → 中 → 強，文字跟著題目）；
              每送錯 2 次也會提早解鎖下一階段。氣泡收起後點右下角助教可以再看一次
    時間到 → 紅色 TLE 大字 1.5 秒，回傳 False

用法：
    from scenes.nthu_oj import run_oj
    ok = run_oj()
"""
import datetime
import random
import re

import pygame

import achievements
from scenes import music, settings, sfx
from scenes import oj_judge
from scenes.alchemy_scene import _panel
from scenes.dialogue_scene import (
    FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, handle_window_event, screen_to_virtual,
)
from scenes.exam_scene import (
    COMPUTER_SEC, _Frame, _NoteView, _draw_ta_hint, _draw_ta_portrait,
    _draw_timer, _is_close_event, _quit, _show_tle, _tick_sound, oj_credentials,
)

# ---------------- 可調整設定 ----------------
SQLI_PATTERNS = [                     # 不分大小寫；帳號或密碼任一欄出現任何一個就算（故意放很寬）
    r"['\"`;#]", r"--", r"/\*", r"\*/",                             # 引號、分號、註解符號
    r"\b(or|and|union|select|drop|table|insert|delete|update|from|where|sleep)\b",   # 常見 SQL 字詞（整個字）
]
DECOY_TEXTS = ["這麼想寫作業喔", "你要不先看看別的"]          # 點干擾作業時依序輪流
AC_HOLD_MS = 1300             # All Accepted 出現後停留多久才進劇情
OJ_HOST = "acm.cs.nthu.edu.tw"
URL_MAX = 100                 # 網址列最多輸入幾個字
CHEAT_WARNING = "上機考中，禁止瀏覽其他網站！"
SEARCH_CHEAT_WORDS = ("google", "claude", "gemini", "chatgpt", "openai", "gpt", "perplexity", "copilot",
                      "stackoverflow", "stack overflow", "github", "bing", "deepseek", "grok", "baidu")
SEARCH_CHEAT_WARNING = "上機考不准開外掛！"
NEWTAB_TITLE = "新分頁"
NEWTAB_PLACEHOLDER = "搜尋或輸入網址"
NEWTAB_BLOCKED = ("無法連線", "考場網路已封鎖")
JUDGING_MS = 800              # 「Judging...」顯示多久才出結果
TOAST_MS = 2600
TLE_COLOR = (235, 45, 45)     # 時間到的 TLE 大字顏色
TLE_HOLD_MS = 1500

# TA 分階段提示：剩幾秒時跳出 [輕, 中, 強]；每送錯 HINT_EARLY_EVERY 次（非 All Accepted）也提早解鎖下一階段
HINT_AT_SEC = (210, 120, 45)
HINT_EARLY_EVERY = 2
HINT_SHOW_MS = 10000          # 氣泡顯示多久（最後 0.5 秒淡出）；之後點右下角助教可再看一次
HINT_LABELS = ("提示 1/3", "提示 2/3", "提示 3/3")

# 作業列表（每次進關洗牌）；最後再加上這次抽到的題目（target）
CONTEST_ROWS = [
    {"contest": "I2P(I)2026_Hu_HW7", "pid": "14077", "title": "Linked List Party", "deadline": "2026/12/24 23:59"},
    {"contest": "Lab_Midterm_Practice", "pid": "14031", "title": "Pointer Maze", "deadline": "2026/12/20 18:00"},
    {"contest": "I2P(I)2026_Hu_Lab11", "pid": "14108", "title": "Too Many Brackets", "deadline": "2026/12/22 15:20"},
]
TARGET_CONTEST = "EECS_Archive_Recovery"
TARGET_DEADLINE = "????/??/?? ??:??"

# Status 頁預填的假紀錄：(幾分鐘前, 帳號, 題號, 結果, 語言)；題號 "TARGET" 會換成這次抽到的題目
FAKE_STATUS = [
    (1, "s112062118", "14077", "AC", "C"),
    (2, "s113062045", "TARGET", "NA 3", "Python 3"),
    (3, "s113062233", "14108", "AC", "C++"),
    (5, "s111062507", "14031", "NA 6", "C"),
    (6, "s113062045", "TARGET", "CE", "Python 3"),
    (8, "s112062118", "14077", "NA 8", "C"),
    (9, "s113062190", "14108", "AC", "C++"),
    (12, "s113062233", "14108", "CE", "C++"),
    (15, "s110062311", "14031", "AC", "C"),
    (19, "s113062190", "14077", "TLE", "C"),
]

# ---- 桌面（1920x1080 虛擬座標）----
# 左上角 x < 270、y < 100 是音量／進度／回標題鈕，右上角是倒數；預設視窗位置兩者都不會蓋到
WIN_W, WIN_H = 1600, 890                 # OJ 視窗大小（約畫面的 83%）
WIN_POS = ((SCREEN_W - WIN_W) // 2, 106)
WIN_KEEP = 240                           # 拖曳時，視窗至少留這麼寬在畫面內（找得回來）
HUD = pygame.Rect(0, 1000, SCREEN_W, 80)  # 工作列
NOTE_BTN = pygame.Rect(30, HUD.y + 10, 220, 60)

# 桌面上藏在視窗後面的助教（預設完全被視窗蓋住）
SCARE_IMG = "char_TA_idle.png"
SCARE_H = 600                            # 藏起來時的高度；中心在 SCARE_CENTER
SCARE_CENTER = (SCREEN_W // 2, 560)
REVEAL_RATIO = 0.3                       # 露出助教面積的幾成就觸發
SCARE_MS = 1200                          # Jump Scare 演出長度（最後 1/4 淡出；期間不能操作，倒數照跑）
SCARE_TEXT = "好好寫上機考！"

# ---- OJ 視窗內（以下 Rect 都是「視窗內座標」，左上角 = 視窗左上角）----
CHROME_H = 96                            # 分頁列 0~48 ＋ 網址列 48~96
TAB = pygame.Rect(150, 8, 440, 40)       # 讓開視窗在預設位置時左上角的遊戲按鈕
URL_BAR = pygame.Rect(150, 54, 1240, 36)
NEW_TAB = pygame.Rect(TAB.right + 6, 8, 300, 40)          # 按「+」開出來的新分頁
SEARCH_BOX = pygame.Rect(0, 0, 860, 66)                    # 新分頁中間的搜尋框（打的字跟網址列同步）
SEARCH_BOX.midtop = (WIN_W // 2, 470)
WIN_BTNS = [pygame.Rect(WIN_W - 150 + i * 48, 6, 44, 36) for i in range(3)]   # － 最小化、□ 裝飾、× 會吐槽
NAV = pygame.Rect(0, CHROME_H, WIN_W, 60)
CONTENT = pygame.Rect(0, NAV.bottom, WIN_W, WIN_H - NAV.bottom)

LOGIN_PANEL = pygame.Rect(0, 0, 820, 470)
LOGIN_PANEL.midtop = (WIN_W // 2, 290)
USER_BOX = pygame.Rect(LOGIN_PANEL.x + 270, LOGIN_PANEL.y + 110, 490, 60)
PASS_BOX = pygame.Rect(LOGIN_PANEL.x + 270, LOGIN_PANEL.y + 200, 490, 60)
LOGIN_BTN = pygame.Rect(LOGIN_PANEL.x + 270, LOGIN_PANEL.y + 295, 180, 62)

H1_Y = CONTENT.y + 14
TABLE_X, TABLE_W = 60, 1480
CONTEST_TOP, ROW_H = 290, 64

EDITOR = pygame.Rect(24, 320, 1290, 502)         # 右緣 x=1314；右側一欄留給 TA；可見 14 行
GUTTER_W = 76
LINE_H = 34
EDIT_PAD = 10
SUBMIT_BTN = pygame.Rect(EDITOR.x, EDITOR.bottom + 10, 180, 50)
RESET_BTN = pygame.Rect(SUBMIT_BTN.right + 24, SUBMIT_BTN.y, 240, 50)
PID_BOX = pygame.Rect(210, 224, 200, 48)
LANG_BOX = pygame.Rect(600, 224, 260, 48)

# TA：視窗右下角那一欄（x > 1330），氣泡在頭像上方往上長；跟著視窗移動，所以永遠不會蓋到編輯框與 Submit
TA_RECT = pygame.Rect(0, 0, 150, 170)
TA_RECT.bottomright = (WIN_W - 14, WIN_H - 6)
TA_BUBBLE = pygame.Rect(0, 0, 256, 150)
TA_BUBBLE.bottomright = (WIN_W - 14, TA_RECT.top - 16)

STATUS_TOP = 280
STATUS_COLS = [("SID", 130), ("Submit Time", 326), ("Username", 180), ("Problem", 434),
               ("Status", 340), ("Source", 150)]                     # 合計 1560
STATUS_X = (WIN_W - sum(w for _, w in STATUS_COLS)) // 2
STATUS_ROW_H = 50
BACK_BTN = pygame.Rect(0, 0, 480, 56)
BACK_BTN.topright = (STATUS_X + sum(w for _, w in STATUS_COLS), CONTENT.y + 10)

# 配色（Bootstrap 3 風格，貼近經典 OJ）
NAV_BG = (26, 54, 104)
NAV_TEXT = (220, 228, 245)
NAV_HOVER = (255, 255, 255)
PAGE_BG = (245, 247, 250)
DARK = (51, 51, 51)
MUTED = (119, 119, 119)
LINK = (35, 82, 160)
BLUE = (51, 122, 183)
BLUE_HOVER = (40, 96, 144)
BORDER = (204, 210, 220)
AC_BG, AC_FG = (223, 240, 216), (60, 118, 61)
NA_BG, NA_FG = (242, 222, 222), (169, 68, 66)
JUDGE_BG, JUDGE_FG = (252, 248, 227), (138, 109, 59)
EDIT_BG = (255, 255, 221)
GUTTER_BG = (238, 236, 200)
CHROME_BG = (222, 225, 230)
TOAST_STYLE = {
    "warn": ((252, 248, 227), (138, 109, 59), (240, 220, 160)),
    "danger": ((242, 222, 222), (169, 68, 66), (225, 180, 180)),
    "info": ((217, 237, 247), (49, 112, 143), (170, 210, 230)),
}
# --------------------------------------------

_PROBLEM_NAMES = {r["pid"]: f'{r["pid"]} - {r["title"]}' for r in CONTEST_ROWS}
_PROBLEM_NAMES.update({p["problem_id"]: f'{p["problem_id"]} - {p["title"]}' for p in oj_judge.PROBLEMS})


def is_sqli(text):
    """帳號／密碼是否像 SQL Injection。"""
    return any(re.search(p, text, re.IGNORECASE) for p in SQLI_PATTERNS)


def is_outside_oj(url):
    """網址列按 Enter 時用：有輸入東西、而且網域不是 OJ_HOST（含直接打關鍵字搜尋）回傳 True。"""
    url = url.strip().lower()
    if not url:
        return False
    url = re.sub(r"^https?://", "", url)
    host = re.split(r"[/?#]", url, maxsplit=1)[0].rsplit("@", 1)[-1].split(":")[0]
    return host.rstrip(".") != OJ_HOST


def _status_label(code):
    """FAKE_STATUS 的結果代碼 → (顯示文字, 是否 AC)。"""
    if code == "AC":
        return "All Accepted (10/10)", True
    if code.startswith("NA"):
        return f"Not Accepted ({code.split()[1]}/10)", False
    return oj_judge.LABELS[code], False


def _clamp_win(x, y):
    """拖曳視窗的邊界：左右至少留 WIN_KEEP 在畫面內；分頁列不能拖出畫面上緣、也不能藏到工作列後面。"""
    x = max(WIN_KEEP - WIN_W, min(x, SCREEN_W - WIN_KEEP))
    y = max(0, min(y, HUD.y - CHROME_H // 2))
    return x, y


def _covered_ratio(r, win):
    """r 被 win 蓋住的面積比例。"""
    c = r.clip(win)
    return c.w * c.h / max(1, r.w * r.h)


def _to_screen_rect(r):
    """虛擬座標的 Rect → 實際視窗座標（給輸入法候選字視窗定位）。"""
    surf = pygame.display.get_surface()
    w, h = surf.get_size()
    s = min(w / SCREEN_W, h / SCREEN_H)
    ox, oy = (w - SCREEN_W * s) / 2, (h - SCREEN_H * s) / 2
    return pygame.Rect(int(ox + r.x * s), int(oy + r.y * s), max(1, int(r.w * s)), max(1, int(r.h * s)))


# ---------------- 程式碼編輯框 ----------------
class _Editor:
    """多行文字編輯：點擊定位游標、方向鍵、Home/End、PageUp/Down、Backspace/Delete、Enter（自動縮排）、Tab（4 格）、滾輪捲動。
    Ctrl+A 全選：接著按 Backspace／Delete 清空，或直接打字取代（想整份重寫時用）。"""

    def __init__(self, text, font):
        self.font = font
        self.set_text(text)

    def set_text(self, text):
        self.lines = text.rstrip("\n").split("\n")
        self.row = self.col = self.scroll = 0
        self.all_sel = False                # Ctrl+A 全選中

    def text(self):
        return "\n".join(self.lines) + "\n"

    @property
    def visible(self):
        return (EDITOR.h - 2 * EDIT_PAD) // LINE_H

    def _clamp(self):
        self.row = max(0, min(self.row, len(self.lines) - 1))
        self.col = max(0, min(self.col, len(self.lines[self.row])))
        if self.row < self.scroll:
            self.scroll = self.row
        elif self.row >= self.scroll + self.visible:
            self.scroll = self.row - self.visible + 1
        self.scroll = max(0, min(self.scroll, max(0, len(self.lines) - self.visible)))

    def _x_of(self, row, col):
        return EDITOR.x + GUTTER_W + EDIT_PAD + self.font.size(self.lines[row][:col])[0]

    def click(self, pos):
        self.all_sel = False
        self.row = self.scroll + (pos[1] - EDITOR.y - EDIT_PAD) // LINE_H
        self.row = max(0, min(self.row, len(self.lines) - 1))
        line = self.lines[self.row]
        best, best_d = 0, None
        for i in range(len(line) + 1):
            d = abs(self._x_of(self.row, i) - pos[0])
            if best_d is None or d < best_d:
                best, best_d = i, d
        self.col = best
        self._clamp()

    def wheel(self, dy):
        self.scroll = max(0, min(self.scroll - dy * 2, max(0, len(self.lines) - self.visible)))

    def insert(self, s):
        if self.all_sel and s:              # 全選時打字：取代整份程式
            self.set_text("")
        for ch in s.replace("\r", ""):
            if ch == "\n":
                self.newline()
            elif ch == "\t":
                self.insert(" " * (4 - self.col % 4))
            elif ch.isprintable():
                line = self.lines[self.row]
                self.lines[self.row] = line[:self.col] + ch + line[self.col:]
                self.col += 1
        self._clamp()

    def newline(self):
        line = self.lines[self.row]
        head, tail = line[:self.col], line[self.col:]
        indent = len(head) - len(head.lstrip(" "))
        if head.rstrip().endswith(":"):
            indent += 4
        self.lines[self.row] = head
        self.lines.insert(self.row + 1, " " * indent + tail.lstrip(" "))
        self.row, self.col = self.row + 1, indent
        self._clamp()

    def key(self, event):
        """處理 KEYDOWN；回傳是否用掉這個按鍵。"""
        k = event.key
        if k == pygame.K_a and event.mod & pygame.KMOD_CTRL:
            self.all_sel = True
            return True
        if self.all_sel:
            self.all_sel = False
            if k in (pygame.K_BACKSPACE, pygame.K_DELETE):
                self.set_text("")
                return True
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
                self.set_text("")
        line = self.lines[self.row]
        if k == pygame.K_LEFT:
            if self.col > 0:
                self.col -= 1
            elif self.row > 0:
                self.row -= 1
                self.col = len(self.lines[self.row])
        elif k == pygame.K_RIGHT:
            if self.col < len(line):
                self.col += 1
            elif self.row < len(self.lines) - 1:
                self.row, self.col = self.row + 1, 0
        elif k == pygame.K_UP:
            self.row -= 1
        elif k == pygame.K_DOWN:
            self.row += 1
        elif k == pygame.K_PAGEUP:
            self.row -= self.visible
        elif k == pygame.K_PAGEDOWN:
            self.row += self.visible
        elif k == pygame.K_HOME:
            indent = len(line) - len(line.lstrip(" "))
            self.col = indent if self.col != indent else 0
        elif k == pygame.K_END:
            self.col = len(line)
        elif k == pygame.K_BACKSPACE:
            if self.col > 0:
                cut = 1
                if line[:self.col].strip() == "" and self.col % 4 == 0:     # 縮排區一次刪 4 格
                    cut = 4
                self.lines[self.row] = line[:self.col - cut] + line[self.col:]
                self.col -= cut
            elif self.row > 0:
                prev = self.lines[self.row - 1]
                self.lines[self.row - 1] = prev + line
                del self.lines[self.row]
                self.row, self.col = self.row - 1, len(prev)
        elif k == pygame.K_DELETE:
            if self.col < len(line):
                self.lines[self.row] = line[:self.col] + line[self.col + 1:]
            elif self.row < len(self.lines) - 1:
                self.lines[self.row] = line + self.lines.pop(self.row + 1)
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.newline()
        elif k == pygame.K_TAB:
            self.insert("\t")
        else:
            return False
        self._clamp()
        return True

    def draw(self, target, small, show_cursor):
        pygame.draw.rect(target, EDIT_BG, EDITOR)
        gutter = pygame.Rect(EDITOR.x, EDITOR.y, GUTTER_W, EDITOR.h)
        pygame.draw.rect(target, GUTTER_BG, gutter)
        pygame.draw.line(target, (200, 196, 150), gutter.topright, gutter.bottomright, 2)
        pygame.draw.rect(target, (170, 170, 140), EDITOR, 2)
        old_clip = target.get_clip()
        target.set_clip(EDITOR.inflate(-4, -4))
        for i in range(self.visible):
            r = self.scroll + i
            if r >= len(self.lines):
                break
            y = EDITOR.y + EDIT_PAD + i * LINE_H
            num = small.render(str(r + 1), FONT_ANTIALIAS, (150, 140, 100))
            target.blit(num, num.get_rect(topright=(gutter.right - 12, y + 1)))
            line = self.lines[r]
            if self.all_sel:                                     # 全選的反白
                w = max(12, self.font.size(line)[0])
                pygame.draw.rect(target, (170, 205, 250), (EDITOR.x + GUTTER_W + EDIT_PAD, y, w, LINE_H))
            color = (0, 120, 0) if line.lstrip().startswith("#") else (20, 20, 20)
            if line:
                target.blit(self.font.render(line, FONT_ANTIALIAS, color), (EDITOR.x + GUTTER_W + EDIT_PAD, y))
            if show_cursor and r == self.row:
                x = self._x_of(r, self.col)
                pygame.draw.rect(target, (0, 0, 0), (x, y + 1, 3, LINE_H - 4))
        target.set_clip(old_clip)
        if len(self.lines) > self.visible:                       # 捲軸
            track = pygame.Rect(EDITOR.right - 12, EDITOR.y + 4, 8, EDITOR.h - 8)
            h = max(30, track.h * self.visible // len(self.lines))
            y = track.y + (track.h - h) * self.scroll // max(1, len(self.lines) - self.visible)
            pygame.draw.rect(target, (200, 196, 160), (track.x, y, track.w, h), border_radius=4)

    def cursor_rect(self):
        y = EDITOR.y + EDIT_PAD + (self.row - self.scroll) * LINE_H
        return pygame.Rect(self._x_of(self.row, self.col), y, 4, LINE_H)


# ---------------- 桌面 ----------------
DESKTOP_ICONS = [            # (名稱, 圖示顏色)；畫在視窗預設位置左右兩側的空白
    ("本機", (110, 170, 230)), ("資源回收筒", (170, 180, 190)), ("上機考說明.pdf", (220, 70, 60)),
    ("八皇后.py", (240, 200, 60)), ("期末報告_final_v3", (60, 110, 200)), ("新增資料夾 (2)", (240, 190, 80)),
]


DESKTOP_POPUPS = {           # 點桌面圖示跳出的小視窗內容
    "本機": ["C:\\ 剩餘空間 0.3 GB / 512 GB", "（全部都是 node_modules）"],
    "資源回收筒": ["資源回收筒（87 個項目）", "裡面裝滿了前幾屆的 TLE 程式碼……",
               "while_true_final.py、hw7_爆搜版.c、八皇后_暴力_v9.py"],
    "上機考說明.pdf": ["1. 考試期間禁止上網、禁止交談。", "2. 程式請送到 NTHU OJ，以 All Accepted 為準。",
                   "3. 請勿將 OJ 視窗丟進資源回收筒。"],
    "八皇后.py": ["這不是剛剛找座位用的嗎？", "現在沒空回味了，快去寫題目！"],
    "期末報告_final_v3": ["無法開啟「期末報告_final_v3.docx」：檔案已毀損。", "（旁邊還有 final_v4 和 final_v4_真的最後版）"],
    "新增資料夾 (2)": ["這個資料夾是空的。"],
}
TASK_BTN = pygame.Rect(NOTE_BTN.right + 24, NOTE_BTN.y, 300, NOTE_BTN.h)   # 工作列上的 OJ 視窗按鈕：最小化／叫回視窗
TASK_LABEL = "NTHU Online Judge"
TASK_ICON_X, TASK_ICON_W, TASK_ICON_GAP, TASK_PAD_R = 16, 22, 12, 22    # 寬度＝圖示＋文字實際寬度＋左右留白（字型載入後算）
MIN_MS = 280                  # 最小化／還原的縮放動畫長度
MIN_HINT = "OJ 視窗縮小了：點工作列的「NTHU Online Judge」叫回來"
TRASH_ICON = "資源回收筒"
TRASH_MS = 900                # OJ 視窗被吸進回收筒、再彈回原位的動畫長度
TRASH_HINT = "移動到 資源回收筒"
TRASH_RESTORED = "已從資源回收筒還原「NTHU Online Judge」"
ICON_COLUMN_W = 320           # 拖曳時滑鼠在左側圖示欄裡就先不判斷 Jump Scare（讓玩家拖得到回收筒）
POPUP_RECT = pygame.Rect(0, 0, 1000, 330)
POPUP_RECT.center = (SCREEN_W // 2, 500)
POPUP_OK = pygame.Rect(0, 0, 180, 56)
POPUP_OK.bottomright = (POPUP_RECT.right - 28, POPUP_RECT.bottom - 24)


def _icon_pos(i):
    """第 i 個桌面圖示的左上角（圖示本體是 56x64，畫在 x+18）。"""
    return (34 if i < 3 else SCREEN_W - 126), 130 + (i % 3) * 150


def _icon_hit_rects():
    """桌面圖示（含下方名稱）的點擊範圍：{名稱: Rect}。"""
    out = {}
    for i, (name, _) in enumerate(DESKTOP_ICONS):
        x, y = _icon_pos(i)
        out[name] = pygame.Rect(x - 14, y - 10, 120, 132)
    return out


ICON_RECTS = _icon_hit_rects()
ICON_LABEL_W, ICON_LABEL_LH = 128, 20      # 桌面圖示名稱：每行最寬多少、行高


def _build_desktop(font):
    """電腦桌面（背景圖 bg_computer.png；沒有就用藍色漸層）＋左右兩側的桌面圖示。工作列另外畫。"""
    from scenes.exam_scene import BG_COMPUTER, _load_bg
    bg = _load_bg(BG_COMPUTER).copy()
    for i, (name, color) in enumerate(DESKTOP_ICONS):
        x, y = _icon_pos(i)
        icon = pygame.Rect(x + 18, y, 56, 64)
        pygame.draw.rect(bg, color, icon, border_radius=6)
        pygame.draw.rect(bg, (255, 255, 255), icon, 2, border_radius=6)
        for k, line in enumerate(_wrap_icon_label(name, font, ICON_LABEL_W)):
            t = pygame.font.Font.render(font, line, FONT_ANTIALIAS, (255, 255, 255))
            sh = pygame.font.Font.render(font, line, FONT_ANTIALIAS, (0, 0, 0))
            r = t.get_rect(midtop=(icon.centerx, icon.bottom + 8 + k * ICON_LABEL_LH))
            bg.blit(sh, r.move(1, 1))
            bg.blit(t, r)
    return bg


def _wrap_icon_label(text, font, max_w):
    """檔名換行：盡量在空白、底線、句點後面斷（像 Windows 桌面），一段還是太長才逐字斷。"""
    import re
    from scenes.i18n import tr
    text = tr(text)
    size = lambda s: pygame.font.Font.size(font, s)[0]      # 已經翻譯過，量原字
    tokens = re.findall(r"[^ _.]+[ _.]*|[ _.]+", text)       # 每段帶著後面的分隔符號
    lines, cur = [], ""
    for tok in tokens:
        if size(cur + tok.rstrip()) <= max_w:
            cur += tok
            continue
        if cur:
            lines.append(cur.rstrip())
            cur = ""
        while size(tok.rstrip()) > max_w:                    # 單一段就超過：逐字斷
            k = len(tok)
            while k > 1 and size(tok[:k]) > max_w:
                k -= 1
            lines.append(tok[:k])
            tok = tok[k:]
        cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    return lines


_scare_cache = {}


def _scare_image():
    """藏在視窗後面的助教：從全畫面立繪裁出人物、縮到 SCARE_H 高；找不到素材就畫一張臉。"""
    if "img" not in _scare_cache:
        from scenes.exam_scene import _load_img
        img = _load_img("char", SCARE_IMG)
        if img is not None:
            img = img.subsurface(img.get_bounding_rect()).copy()
            img = pygame.transform.smoothscale(img, (int(img.get_width() * SCARE_H / img.get_height()), SCARE_H))
        else:
            img = pygame.Surface((420, SCARE_H), pygame.SRCALPHA)
            pygame.draw.ellipse(img, (240, 210, 180), (40, 60, 340, 420))
            for ex in (140, 280):
                pygame.draw.circle(img, (255, 255, 255), (ex, 230), 40)
                pygame.draw.circle(img, (0, 0, 0), (ex, 236), 18)
        _scare_cache["img"] = img
    return _scare_cache["img"]


# ---------------- 主程式 ----------------
def run_oj():
    """All Accepted 回傳 True；時間到回傳 False。"""
    old_repeat = pygame.key.get_repeat()
    pygame.key.set_repeat(400, 35)
    pygame.key.start_text_input()
    try:
        return _OJ().run()
    finally:
        pygame.key.stop_text_input()
        pygame.key.set_repeat(*old_repeat)


class _OJ:
    def __init__(self):
        self.user, self.pw = oj_credentials()     # 這一局紙條上的帳密
        self.frame = _Frame()
        self.clock = pygame.time.Clock()
        self.f32, self.f48 = _make_font(32), _make_font(48)
        self.f16 = _make_font(16)
        TASK_BTN.width = TASK_ICON_X + TASK_ICON_W + TASK_ICON_GAP + self.f32.size(TASK_LABEL)[0] + TASK_PAD_R
        self.win = pygame.Rect(WIN_POS, (WIN_W, WIN_H))   # OJ 視窗在桌面上的位置（可拖曳）
        self.surf = pygame.Surface((WIN_W, WIN_H)).convert()   # 視窗內容先畫在這裡，再貼到桌面
        self.shadow = pygame.Surface((WIN_W + 24, WIN_H + 24), pygame.SRCALPHA)
        pygame.draw.rect(self.shadow, (0, 0, 0, 90), self.shadow.get_rect(), border_radius=16)
        self.scare_big = None               # Jump Scare 放到最大時的圖（第一次用到才縮放）
        self.drag = None                    # 拖曳中：滑鼠相對視窗左上角的位移
        self.desktop = _build_desktop(self.f16)
        self.scare_img = _scare_image()
        self.scare_rect = self.scare_img.get_rect(center=SCARE_CENTER)
        self.scared = False                 # 這次進關已經嚇過了（嚇完助教就不在桌面上了）
        self.sqli_noticed = False           # 這次進關已經跳過「我們是好駭客」通知
        self.popup = None                   # 開著的桌面圖示小視窗（圖示名稱）
        self.trash_ms = 0                   # > 0：視窗丟進回收筒的動畫中
        self.trash_from = None              # 視窗放開時的位置（動畫起點）
        self.minimized = False              # 視窗縮在工作列
        self.min_ms = 0                     # > 0：最小化／還原動畫中
        self.min_to = None                  # 動畫結束後 minimized 變成什麼
        self.scare_ms = 0                   # > 0：Jump Scare 演出中
        self.page = "login"
        self.logged_in = False
        self.fields = {"user": "", "pass": ""}
        self.focus = "user"
        self.login_error = ""
        self.toast = None                   # (文字, 樣式, 剩餘 ms)
        self.decoy_i = 0
        self.problem = random.choice(oj_judge.PROBLEMS)       # 每次進關（含重玩）重抽
        self.pid = self.problem["problem_id"]
        self.rows = [dict(r) for r in CONTEST_ROWS] + [{
            "contest": TARGET_CONTEST, "pid": self.pid, "title": self.problem["title"],
            "deadline": TARGET_DEADLINE, "target": True}]
        random.shuffle(self.rows)
        self.editor = _Editor(oj_judge.starter_code(self.problem), self.f32)
        self.hint_level = 0                 # 已解鎖幾階段 TA 提示
        self.hint_ms = 0                    # 氣泡剩餘顯示時間
        self.wrong = 0                      # 送出但沒 All Accepted 的次數
        self.note = None                    # 開著時是 _NoteView
        self.vmouse = (0, 0)                # 滑鼠：1920x1080 虛擬座標
        self.mouse = (-1, -1)               # 滑鼠：視窗內座標（不在視窗上時落在視窗外）
        self.total_sec = settings.diff("oj_time_sec")        # 難度：settings.DIFFICULTY（COMPUTER_SEC 是 normal 的值）
        self.remaining_ms = self.total_sec * 1000
        self.tick = {}
        self.blink = 0
        self.judging = None                 # {"row": dict, "ms": int, "job": oj_judge.Job}
        self.ac_hold = None                 # All Accepted 後倒數幾 ms 進劇情
        self.ime_rect = None
        self.url = None                     # 網址列輸入中的文字；None = 沒在輸入
        self.url_cur = 0                    # 游標位置
        self.url_all = False                # 全選中（下一次打字整段取代）
        self.tab = "oj"                     # 目前看的分頁："oj" 或 "new"（按「+」開的新分頁）
        self.newtab = False                 # 新分頁開著嗎
        self.blocked = None                 # 新分頁上一次送出的文字（顯示「考場網路已封鎖」）
        now = datetime.datetime.now().replace(microsecond=0)
        self.now = now
        sid = 3218840
        self.status = []
        for mins, user, pid, code, lang in FAKE_STATUS:
            label, ok = _status_label(code)
            self.status.append({"sid": sid, "time": now - datetime.timedelta(minutes=mins, seconds=random.randint(0, 59)),
                                "user": user, "pid": self.pid if pid == "TARGET" else pid,
                                "label": label, "ok": ok, "lang": lang})
            sid -= random.randint(3, 40)
        self.next_sid = self.status[0]["sid"] + random.randint(5, 30)
        self.nav_rects = self._layout_nav()

    # ---------- 導覽列 ----------
    def _layout_nav(self):
        rects = {}
        brand = self.f48.render("NTHU Online Judge", FONT_ANTIALIAS, NAV_HOVER)
        rects["brand"] = brand.get_rect(midleft=(40, NAV.centery))
        x = rects["brand"].right + 44
        for name in ("Contest", "Problem", "Submit", "Status", "Search Site"):
            w = self.f32.size(name)[0]
            rects[name] = pygame.Rect(x - 14, NAV.y, w + 28, NAV.h)
            x += w + 28
        lw = self.f32.size("Logout")[0]
        rects["Logout"] = pygame.Rect(WIN_W - 20 - lw - 28, NAV.y, lw + 28, NAV.h)
        rects["Login"] = rects["Logout"].copy()
        uw = self.f32.size(self.user)[0] + 28
        rects["user"] = pygame.Rect(rects["Logout"].x - uw, NAV.y, uw, NAV.h)
        assert rects["Search Site"].right <= rects["user"].x, "導覽列太擠：帳號會蓋到 Search Site"
        return rects

    def _nav_hit(self, pos):
        """pos（視窗內座標）點到的導覽列項目名稱；沒點到回傳 None。"""
        for name, r in self.nav_rects.items():
            if name == "user" or not r.collidepoint(pos):
                continue
            if name in ("Logout", "Login") and (name == "Logout") != self.logged_in:
                continue
            return name
        return None

    def _is_drag_handle(self, pos):
        """分頁列／網址列兩旁（視窗按鈕、分頁、「+」、網址輸入框除外）與導覽列的空白處可以拖曳視窗。"""
        if URL_BAR.collidepoint(pos):
            return False
        if pos[1] < CHROME_H:
            return not any(b.collidepoint(pos) for b in WIN_BTNS + self._tab_rects())
        return self.tab == "oj" and NAV.collidepoint(pos) and self._nav_hit(pos) is None

    # ---------- 分頁 ----------
    def _plus_rect(self):
        return pygame.Rect((NEW_TAB if self.newtab else TAB).right + 10, 10, 36, 36)

    def _tab_rects(self):
        return [TAB, self._plus_rect()] + ([NEW_TAB] if self.newtab else [])

    @staticmethod
    def _close_rect(tab):
        return pygame.Rect(tab.right - 42, tab.y + 4, 32, 32)

    def _open_newtab(self):
        self.newtab = True
        self.blocked = None
        self._switch_tab("new")
        sfx.play("pickup")

    def _close_newtab(self):
        self.newtab = False
        self.blocked = None
        self._switch_tab("oj")
        sfx.play("cancel")

    def _switch_tab(self, tab):
        self.tab = tab
        self.ime_rect = None
        if tab == "new":                    # 新分頁一打開就能直接打字
            self.url, self.url_cur, self.url_all = "", 0, False
        else:
            self.url = None

    def _click_tabs(self, pos):
        """點到分頁列上的分頁、×、「+」就處理並回傳 True。"""
        if self._plus_rect().collidepoint(pos):
            if self.newtab:
                self._switch_tab("new")
            else:
                self._open_newtab()
            return True
        if self.newtab and NEW_TAB.collidepoint(pos):
            if self._close_rect(NEW_TAB).collidepoint(pos):
                self._close_newtab()
            else:
                self._switch_tab("new")
            return True
        if TAB.collidepoint(pos):
            if self._close_rect(TAB).collidepoint(pos):
                sfx.play("buzz")
                self._say("上機考中，不能關掉 OJ！", "danger")
            elif self.tab != "oj":
                self._switch_tab("oj")
                sfx.play("pickup")
            return True
        return False

    def _search(self, text):
        """新分頁按 Enter：搜尋／AI 關鍵字 → 作弊未遂；OJ 網址 → 切回 OJ；其他 → 考場網路已封鎖。"""
        low = text.strip().lower()
        if not low:
            return
        if any(w in low for w in SEARCH_CHEAT_WORDS):
            sfx.play("buzz")
            self._close_newtab()
            self._say(SEARCH_CHEAT_WARNING, "danger")
            achievements.unlock("cheat_attempt")            # 「作弊未遂」；只解鎖一次、不重複跳通知
        elif not is_outside_oj(low):
            self._close_newtab()
        else:
            sfx.play("buzz")
            self.blocked = text.strip()

    def _say(self, text, style="info", ms=TOAST_MS):
        self.toast = (text, style, ms)

    # ---------- 網址列 ----------
    def _page_url(self):
        if self.tab == "new":
            return ""
        path = {"login": "users/login/", "contest": "contest/", "submit": f"users/submit/{self.pid}",
                "status": "status/"}[self.page]
        return f"https://{OJ_HOST}/{path}"

    def _click_url(self, pos):
        """第一下：進入輸入並全選（跟瀏覽器一樣）；再點一下：把游標移到點的位置。"""
        if self.url is None:
            self.url = self._page_url()
            self.url_cur, self.url_all = len(self.url), True
        else:
            x = pos[0] - (URL_BAR.x + 24) + self._url_scroll()
            self.url_cur = min(range(len(self.url) + 1),
                               key=lambda i: abs(self.f32.size(self.url[:i])[0] - x))
            self.url_all = False
        self.ime_rect = None

    def _url_scroll(self):
        """網址太長時往左捲，讓游標留在框內。"""
        return max(0, self.f32.size(self.url[:self.url_cur])[0] - (URL_BAR.w - 48))

    def _url_insert(self, text):
        text = "".join(c for c in text if c.isprintable())
        if not text:
            return
        if self.url_all:
            self.url, self.url_cur, self.url_all = "", 0, False
        text = text[:URL_MAX - len(self.url)]
        self.url = self.url[:self.url_cur] + text + self.url[self.url_cur:]
        self.url_cur += len(text)

    def _url_key(self, event):
        k = event.key
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._url_enter()
        elif k == pygame.K_ESCAPE:
            self.url = None
        elif k == pygame.K_a and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
            self.url_cur, self.url_all = len(self.url), True
        elif k in (pygame.K_BACKSPACE, pygame.K_DELETE) and self.url_all:
            self.url, self.url_cur, self.url_all = "", 0, False
        elif k == pygame.K_BACKSPACE and self.url_cur:
            self.url = self.url[:self.url_cur - 1] + self.url[self.url_cur:]
            self.url_cur -= 1
        elif k == pygame.K_DELETE:
            self.url = self.url[:self.url_cur] + self.url[self.url_cur + 1:]
        elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END):
            to = {pygame.K_LEFT: 0 if self.url_all else self.url_cur - 1,
                  pygame.K_RIGHT: len(self.url) if self.url_all else self.url_cur + 1,
                  pygame.K_HOME: 0, pygame.K_END: len(self.url)}[k]
            self.url_cur, self.url_all = max(0, min(len(self.url), to)), False

    def _url_enter(self):
        if self.tab == "new":
            text, self.url = self.url, ""
            self.url_cur, self.url_all = 0, False
            self._search(text)
            return
        outside = is_outside_oj(self.url)
        self.url = None                     # 網址列一律跳回目前頁面的網址
        if outside:
            sfx.play("buzz")
            self._say(CHEAT_WARNING, "danger")
            achievements.unlock("cheat_attempt", renotify=True)   # 「作弊未遂」；已解鎖過也再跳一次通知

    def _go(self, page):
        self.url = None
        self.page = page
        self.ime_rect = None

    def _nav_click(self, name):
        sfx.play("advance")
        if name in ("Login",):
            self._go("login")
            return
        if not self.logged_in:
            self._say("請先登入（Please login first）", "info")
            self._go("login")
            return
        if name in ("brand", "Contest", "Problem"):
            self._go("contest")
        elif name == "Submit":
            self._go("submit")
        elif name == "Status":
            self._go("status")
        elif name == "Search Site":
            self._say("Search Site 維護中", "warn")
        elif name == "Logout":
            self.logged_in = False
            self.fields = {"user": "", "pass": ""}
            self.focus = "user"
            self.login_error = ""
            self._go("login")

    # ---------- 動作 ----------
    def _login(self):
        user, pw = self.fields["user"], self.fields["pass"]
        if is_sqli(user) or is_sqli(pw):
            # 只解鎖成就（右側 Steam 風格通知＋成就音效；已解鎖過不會再跳）；登入照一般失敗處理，不放行
            if not self.sqli_noticed:              # 同一次進關只跳一次通知，連按 Submit 不會洗版
                self.sqli_noticed = True
                achievements.unlock("good_hacker", renotify=True)
            self._login_failed(user)
            return
        if user.strip() == self.user and pw == self.pw:
            sfx.play("success")
            self.logged_in = True
            self.login_error = ""
            self._say(f"Welcome back, {self.user}!", "info", 1800)
            self._go("contest")
            return
        sfx.play("buzz")
        self._login_failed(user)

    def _login_failed(self, user):
        self.login_error = "Login failed：帳號或密碼錯誤"
        self.fields["pass"] = ""
        self.focus = "pass" if user else "user"

    def _submit(self):
        sfx.play("pickup")
        row = {"sid": self.next_sid, "time": datetime.datetime.now().replace(microsecond=0),
               "user": self.user, "pid": self.pid, "label": "Judging...", "ok": None,
               "lang": "Python 3", "mine": True}
        self.next_sid += random.randint(2, 9)
        self.status.insert(0, row)
        self.judging = {"row": row, "ms": JUDGING_MS,                 # 背景判題，Judging... 至少顯示 JUDGING_MS
                        "job": oj_judge.Job(self.editor.text(), self.problem)}
        self._go("status")

    def _finish_judging(self):
        row = self.judging["row"]
        result = self.judging["job"].result
        self.judging = None
        row["label"] = result["label"]
        row["ok"] = result["verdict"] == "AC"
        if row["ok"]:
            sfx.play("success")
            self.ac_hold = AC_HOLD_MS
            self.hint_ms = 0
        else:
            sfx.play("buzz")
            self.wrong += 1

    def _update_hints(self):
        """時間到或送錯次數夠了就解鎖下一階段提示（一次一階段，每階段只觸發一次）。"""
        if self.hint_level >= len(HINT_AT_SEC) or self.ac_hold is not None:
            return
        due = self.remaining_ms <= HINT_AT_SEC[self.hint_level] * 1000 * self.total_sec / COMPUTER_SEC   # 提示時間點跟著總時間等比例縮放
        early = self.wrong >= HINT_EARLY_EVERY * (self.hint_level + 1)
        if due or early:
            self.hint_level += 1
            self.hint_ms = HINT_SHOW_MS
            sfx.play("paper")

    def _hint_text(self):
        return f"{HINT_LABELS[self.hint_level - 1]}：{self.problem['hints'][self.hint_level - 1]}"

    def _stage_ms(self):
        """進入 OJ 階段後經過的毫秒數（每次進關都重新建立 _OJ，所以重試會歸零）。"""
        return self.total_sec * 1000 - self.remaining_ms

    # ---------- 拖曳與 Jump Scare ----------
    def _move_win(self):
        x, y = _clamp_win(self.vmouse[0] - self.drag[0], self.vmouse[1] - self.drag[1])
        self.win.topleft = (x, y)
        self.ime_rect = None

    def _set_minimized(self, value):
        """開始最小化（True）或還原（False）的動畫；動畫結束才真的切換。"""
        self.drag = None
        self.min_ms, self.min_to = MIN_MS, value
        if not value:
            self.minimized = False          # 還原：動畫一開始視窗就算回來了（畫面上從工作列長出來）
        self.ime_rect = None
        sfx.play("pickup" if value else "paper")

    def _over_trash(self):
        return ICON_RECTS[TRASH_ICON].inflate(20, 20).collidepoint(self.vmouse)

    def _icon_at(self, vpos):
        """桌面上（沒被 OJ 視窗蓋住的地方）滑鼠下的圖示名稱。"""
        if not self.minimized and self.win.collidepoint(vpos):
            return None
        return next((n for n, r in ICON_RECTS.items() if r.collidepoint(vpos)), None)

    def _drop_in_trash(self):
        """OJ 視窗被丟進回收筒：播吸進去再彈回來的動畫，視窗直接回到預設位置（不會弄丟）。"""
        self.trash_from = self.win.copy()
        self.win.topleft = WIN_POS
        self.trash_ms = TRASH_MS
        self._set_mouse(self.vmouse)
        self.ime_rect = None
        sfx.play("drop")
        achievements.unlock("exam_trash")            # 「上機考垃圾」；只解鎖一次

    def _check_reveal(self):
        """視窗被拖開、後面的助教露出超過 REVEAL_RATIO → Jump Scare（每次進關一次）＋成就。"""
        if self.scared or self.ac_hold is not None or self.trash_ms or self.min_ms:
            return
        if self.drag and self.vmouse[0] < ICON_COLUMN_W:   # 正往左邊圖示欄（回收筒）拖：放開時再判斷
            return
        revealed = 1.0 if self.minimized else 1 - _covered_ratio(self.scare_rect, self.win)
        if revealed >= REVEAL_RATIO:
            self.scared = True
            self.scare_ms = SCARE_MS
            self.drag = None                         # 嚇到放開滑鼠
            sfx.play("jumpscare")
            achievements.unlock("focus_on_exam", renotify=True)   # 「好好寫上機考」；已解鎖過也再跳一次通知

    # ---------- 事件 ----------
    def _click(self, pos):
        """pos 是視窗內座標。"""
        name = self._nav_hit(pos) if self.tab == "oj" else None
        if name:
            self._nav_click(name)
            return
        if WIN_BTNS[0].collidepoint(pos):
            self._set_minimized(True)
            return
        if WIN_BTNS[2].collidepoint(pos):
            sfx.play("buzz")
            self._say("上機考中，不能關掉 OJ！", "danger")
            return
        if pos[1] < CHROME_H and self._click_tabs(pos):
            return
        if self.tab == "new":
            if SEARCH_BOX.collidepoint(pos) and self.url is None:
                self._switch_tab("new")
            return
        if self.hint_level and TA_RECT.collidepoint(pos):       # 點助教：收起／再看一次目前的提示
            self.hint_ms = 0 if self.hint_ms > 500 else HINT_SHOW_MS
            sfx.play("paper")
            return
        if self.page == "login":
            if USER_BOX.collidepoint(pos):
                self.focus = "user"
            elif PASS_BOX.collidepoint(pos):
                self.focus = "pass"
            elif LOGIN_BTN.collidepoint(pos):
                self._login()
        elif self.page == "contest":
            for i, row in enumerate(self.rows):
                if self._contest_row_rect(i).collidepoint(pos):
                    if row.get("target"):
                        sfx.play("door")
                        self._go("submit")
                    else:
                        sfx.play("buzz")
                        self._say(DECOY_TEXTS[self.decoy_i % len(DECOY_TEXTS)], "danger")
                        self.decoy_i += 1
                    return
        elif self.page == "submit":
            if EDITOR.collidepoint(pos):
                self.editor.click(pos)
            elif SUBMIT_BTN.collidepoint(pos):
                self._submit()
            elif RESET_BTN.collidepoint(pos):
                self.editor.set_text(oj_judge.starter_code(self.problem))
                sfx.play("cancel")
                self._say("已還原成預設程式", "info", 1500)
            elif LANG_BOX.collidepoint(pos):
                self._say("這題只收 Python 3 喔", "info")
        elif self.page == "status":
            if self._can_go_back() and BACK_BTN.collidepoint(pos):
                sfx.play("advance")
                self._go("submit")

    def _can_go_back(self):
        mine = [r for r in self.status if r.get("mine")]
        return bool(mine) and mine[0]["ok"] is False and self.judging is None

    def _key(self, event):
        if self.tab == "new":                       # 新分頁：打字一律進搜尋框（網址列）
            self._switch_tab("new")
            self._url_key(event)
        elif self.page == "login":
            if event.key == pygame.K_TAB:
                self.focus = "pass" if self.focus == "user" else "user"
            elif event.key == pygame.K_BACKSPACE:
                self.fields[self.focus] = self.fields[self.focus][:-1]
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._login()
        elif self.page == "submit":
            self.editor.key(event)

    def _text(self, text):
        if self.tab == "new":
            self._switch_tab("new")
            self._url_insert(text)
        elif self.page == "login":
            text = "".join(c for c in text if c.isprintable())
            self.fields[self.focus] = (self.fields[self.focus] + text)[:40]
        elif self.page == "submit":
            self.editor.insert(text)

    def _set_mouse(self, vpos):
        self.vmouse = vpos
        self.mouse = (vpos[0] - self.win.x, vpos[1] - self.win.y)

    def _handle(self, event):
        if event.type == pygame.MOUSEMOTION:
            self._set_mouse(screen_to_virtual(event.pos, clamp=True))
            if self.drag:
                self._move_win()
            return
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.drag and self._over_trash():
                self._drop_in_trash()
            self.drag = None
            return
        if self.note is not None:
            if self.note.handle(event):
                self.note = None
                sfx.play("paper")
            return
        if self.popup is not None:                          # 桌面小視窗：點一下或按 Esc／空白／Enter 關掉
            if _is_close_event(event):
                self.popup = None
                sfx.play("cancel")
            return
        if self.ac_hold is not None or self.scare_ms > 0 or self.trash_ms or self.min_ms:
            return                                          # AC 停留、被嚇、回收筒／最小化動畫：不接受操作
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            vpos = screen_to_virtual(event.pos)
            if vpos is None:
                return
            self._set_mouse(vpos)
            self.blink = 0
            if not self.minimized and self.win.collidepoint(vpos) and URL_BAR.collidepoint(self.mouse):
                self._click_url(self.mouse)
                return
            if (self.tab == "new" and not self.minimized and self.win.collidepoint(vpos)
                    and SEARCH_BOX.collidepoint(self.mouse)):
                if self.url is None:
                    self._switch_tab("new")
                return
            self.url = None                                 # 點別的地方：取消網址輸入
            if NOTE_BTN.collidepoint(vpos):
                self.note = _NoteView(self._stage_ms)   # 對折按鈕依進入 OJ 後經過的時間解鎖
                sfx.play("paper")
            elif TASK_BTN.collidepoint(vpos):
                self._set_minimized(not self.minimized)
            elif not self.minimized and self.win.collidepoint(vpos):
                if self._is_drag_handle(self.mouse):
                    self.drag = self.mouse
                else:
                    self._click(self.mouse)
            elif self._icon_at(vpos):
                self.popup = self._icon_at(vpos)
                sfx.play("pickup")
        elif (event.type == pygame.MOUSEWHEEL and not self.minimized and self.tab == "oj"
              and self.page == "submit" and EDITOR.collidepoint(self.mouse)):
            self.editor.wheel(event.y)
        elif self.minimized:                                # 視窗縮著：打字、滾輪都不會進 OJ
            return
        elif event.type == pygame.KEYDOWN:
            self.blink = 0
            if self.url is not None:
                self._url_key(event)
            else:
                self._key(event)
        elif event.type == pygame.TEXTINPUT:
            self.blink = 0
            if self.url is not None:
                self._url_insert(event.text)
            else:
                self._text(event.text)

    # ---------- 主迴圈 ----------
    def run(self):
        music.play("tension")
        pygame.event.clear()
        self.clock.tick()
        while True:
            dt = self.clock.tick(60)
            self.remaining_ms -= dt
            self.blink = (self.blink + dt) % 1000
            if self.note is not None:
                self.note.update(dt)
            if self.toast:
                t, s, ms = self.toast
                self.toast = (t, s, ms - dt) if ms > dt else None
            self.hint_ms = max(0, self.hint_ms - dt)
            self.scare_ms = max(0, self.scare_ms - dt)
            if self.min_ms:
                self.min_ms = max(0, self.min_ms - dt)
                if not self.min_ms:
                    self.minimized = self.min_to
            if self.trash_ms:
                self.trash_ms = max(0, self.trash_ms - dt)
                if not self.trash_ms:
                    self._say(TRASH_RESTORED, "info")
            if self.judging:
                self.judging["ms"] -= dt
                if self.judging["ms"] <= 0 and self.judging["job"].done():
                    self._finish_judging()
            if self.ac_hold is not None:
                self.ac_hold -= dt
                if self.ac_hold <= 0:
                    return True
            elif self.remaining_ms <= 0:
                self.scare_ms = 0
                self._draw()
                _show_tle(self.frame.canvas.copy(), TLE_COLOR, TLE_HOLD_MS)
                return False
            self._update_hints()
            _tick_sound(self.tick, self.remaining_ms)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    _quit()
                elif handle_window_event(event):
                    continue
                self._handle(event)
            self._check_reveal()
            self._update_ime()
            self._draw()

    def _update_ime(self):
        """把輸入法候選字視窗放在目前的輸入位置旁邊。"""
        if self.minimized:
            return
        if self.url is not None:
            x = URL_BAR.x + 24 + self.f32.size(self.url[:self.url_cur])[0] - self._url_scroll()
            r = pygame.Rect(x, URL_BAR.y, 4, URL_BAR.h)
        elif self.tab == "new":
            return
        elif self.page == "login":
            box = USER_BOX if self.focus == "user" else PASS_BOX
            r = pygame.Rect(box.x + 16 + self.f32.size(self._shown(self.focus))[0], box.y, 4, box.h)
        elif self.page == "submit":
            r = self.editor.cursor_rect()
        else:
            return
        sr = _to_screen_rect(r.move(self.win.topleft))
        if sr != self.ime_rect:
            self.ime_rect = sr
            pygame.key.set_text_input_rect(sr)

    # ---------- 繪圖 ----------
    def _shown(self, field):
        v = self.fields[field]
        return "●" * len(v) if field == "pass" else v

    def _draw(self):
        target = self.frame.begin()
        target.blit(self.desktop, (0, 0))
        self._draw_icon_highlight(target)
        if not self.scared:
            target.blit(self.scare_img, self.scare_rect)          # 平常就在視窗後面盯著你；嚇完就走了
        page = self.surf
        page.fill(PAGE_BG)
        self._draw_chrome(page)
        if self.tab == "new":
            self._draw_newtab(page)
        else:
            self._draw_nav(page)
            getattr(self, f"_draw_{self.page}")(page)
        if self.toast:
            self._draw_toast(page)
        self._draw_ta(page)
        if self.trash_ms:
            self._draw_trash_anim(target, page)
        elif self.min_ms:
            k = 1 - self.min_ms / MIN_MS                          # 0 → 1
            k = k * k if self.min_to else 1 - (1 - k) ** 2
            a, b = (self.win, TASK_BTN) if self.min_to else (TASK_BTN, self.win)
            self._draw_win_lerp(target, page, a, b, k)
        elif self.minimized:
            pass                                                  # 縮在工作列：只看得到桌面
        else:
            over_trash = self.drag is not None and self._over_trash()
            page.set_alpha(150 if over_trash else None)        # 拖到回收筒上：視窗半透明，看得到回收筒
            target.blit(self.shadow, (self.win.x - 6, self.win.y + 2))
            target.blit(page, self.win)
            pygame.draw.rect(target, (70, 76, 90), self.win, 2)
            if over_trash:
                self._draw_tip(target, TRASH_HINT, (self.vmouse[0] + 24, self.vmouse[1] + 28))
        self._draw_hud(target)
        _draw_timer(target, self.f48, self.remaining_ms, None)
        if self.popup is not None:
            self._draw_popup(target)
        if self.note is not None:
            self.note.draw(target, self.f32, self.vmouse)
            _draw_timer(target, self.f48, self.remaining_ms, None)
        if self.scare_ms:
            self._draw_scare(target)
        self.frame.end()

    def _draw_icon_highlight(self, target):
        """桌面圖示：滑鼠移上去（沒被視窗蓋住時）有淡藍色選取框；拖視窗經過回收筒時框更亮。"""
        if self.drag is not None:
            name = TRASH_ICON if self._over_trash() else None
        elif self.popup is not None or self.note is not None or self.trash_ms:
            name = TRASH_ICON if self.trash_ms else None
        else:
            name = self._icon_at(self.vmouse)
        if name is None:
            return
        r = ICON_RECTS[name]
        strong = self.drag is not None or self.trash_ms
        hl = pygame.Surface(r.size, pygame.SRCALPHA)
        hl.fill((160, 210, 255, 110 if strong else 60))
        target.blit(hl, r)
        pygame.draw.rect(target, (190, 225, 255), r, 2)

    def _draw_tip(self, target, text, pos):
        t = self.f16.render(text, FONT_ANTIALIAS, DARK)
        r = t.get_rect(topleft=pos).inflate(16, 10)
        pygame.draw.rect(target, (250, 250, 252), r)
        pygame.draw.rect(target, (120, 126, 140), r, 1)
        target.blit(t, t.get_rect(center=r.center))

    def _draw_trash_anim(self, target, page):
        """視窗縮小吸進回收筒（前半），再從回收筒彈回預設位置（後半）。"""
        t = 1 - self.trash_ms / TRASH_MS
        hole = pygame.Rect(0, 0, 40, 24)
        hole.center = ICON_RECTS[TRASH_ICON].move(0, -20).center
        if t < 0.5:
            k = (t / 0.5) ** 2                               # 越來越快被吸進去
            a, b = self.trash_from, hole
        else:
            k = 1 - (1 - (t - 0.5) / 0.5) ** 3               # 彈出來後減速
            a, b = hole, self.win
        self._draw_win_lerp(target, page, a, b, k)

    def _draw_win_lerp(self, target, page, a, b, k):
        """把視窗畫成從 a 縮放／移動到 b 的第 k（0~1）格。"""
        r = pygame.Rect(round(a.x + (b.x - a.x) * k), round(a.y + (b.y - a.y) * k),
                        max(1, round(a.w + (b.w - a.w) * k)), max(1, round(a.h + (b.h - a.h) * k)))
        page.set_alpha(None)
        target.blit(pygame.transform.scale(page, r.size), r)
        pygame.draw.rect(target, (70, 76, 90), r, 2)

    def _draw_popup(self, target):
        """點桌面圖示跳出的小視窗（假的 Windows 對話框）。"""
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 90))
        target.blit(shade, (0, 0))
        r = POPUP_RECT
        pygame.draw.rect(target, (0, 0, 0), r.move(6, 8), border_radius=8)
        pygame.draw.rect(target, (250, 250, 252), r, border_radius=8)
        bar = pygame.Rect(r.x, r.y, r.w, 56)
        pygame.draw.rect(target, CHROME_BG, bar, border_top_left_radius=8, border_top_right_radius=8)
        target.blit(self.f32.render(self.popup, FONT_ANTIALIAS, DARK), (r.x + 24, r.y + 12))
        target.blit(self.f32.render("×", FONT_ANTIALIAS, MUTED), (r.right - 44, r.y + 12))
        for k, line in enumerate(DESKTOP_POPUPS.get(self.popup, [])):
            target.blit(self.f32.render(line, FONT_ANTIALIAS, DARK), (r.x + 40, bar.bottom + 30 + k * 48))
        hov = POPUP_OK.collidepoint(self.vmouse)
        pygame.draw.rect(target, NAV_BG if hov else (60, 110, 190), POPUP_OK, border_radius=6)
        ok = self.f32.render("確定", FONT_ANTIALIAS, (255, 255, 255))
        target.blit(ok, ok.get_rect(center=POPUP_OK.center))

    def _draw_scare(self, target):
        """Jump Scare：助教瞬間放大衝到眼前＋震動＋紅色閃光，最後淡出。"""
        t = 1 - self.scare_ms / SCARE_MS                  # 0 → 1
        grow = min(1.0, t / 0.12)                           # 前 0.17 秒衝出來
        fade = 1.0 if t < 0.75 else (1 - t) / 0.25          # 最後 1/4 淡出
        flash = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        flash.fill((255, 255, 255, int(200 * max(0.0, 1 - t / 0.08))) if t < 0.08
                   else (150, 0, 0, int(110 * fade)))
        target.blit(flash, (0, 0))
        h = int(SCARE_H + (SCREEN_H * 1.45 - SCARE_H) * grow)
        w = int(self.scare_img.get_width() * h / self.scare_img.get_height())
        if grow < 1:
            img = pygame.transform.smoothscale(self.scare_img, (w, h))
        else:                                               # 放到最大之後尺寸固定，縮放一次就好
            if self.scare_big is None:
                self.scare_big = pygame.transform.smoothscale(self.scare_img, (w, h))
            img = self.scare_big
        img.set_alpha(int(255 * fade))
        amp = int(36 * fade)
        cx = SCREEN_W // 2 + random.randint(-amp, amp)
        cy = int(SCARE_CENTER[1] + (SCREEN_H * 0.62 - SCARE_CENTER[1]) * grow) + random.randint(-amp, amp)
        target.blit(img, img.get_rect(center=(cx, cy)))
        if t > 0.1:
            if "text" not in _scare_cache:
                from scenes.fishing_scene import _outlined
                _scare_cache["text"] = _outlined(_make_font(96), SCARE_TEXT, (255, 60, 60), 6)
            txt = _scare_cache["text"]
            txt.set_alpha(int(255 * fade))
            target.blit(txt, txt.get_rect(midbottom=(SCREEN_W // 2 + random.randint(-amp, amp) // 3,
                                                     SCREEN_H - 60)))

    def _draw_tab(self, target, rect, title, active):
        hov = self.note is None and rect.collidepoint(self.mouse)
        color = (250, 250, 252) if active else (236, 238, 242) if hov else CHROME_BG
        pygame.draw.rect(target, color, rect, border_top_left_radius=10, border_top_right_radius=10)
        x = rect.x + 14
        if title == "NTHU Online Judge":
            icon = pygame.Rect(x, rect.y + 9, 22, 22)
            pygame.draw.rect(target, NAV_BG, icon, border_radius=4)
            target.blit(self.f16.render("OJ", FONT_ANTIALIAS, (255, 255, 255)), (icon.x + 3, icon.y + 3))
            x = icon.right + 14
        target.blit(self.f32.render(title, FONT_ANTIALIAS, DARK if active else MUTED), (x, rect.y + 4))
        cr = self._close_rect(rect)
        if self.note is None and cr.collidepoint(self.mouse):
            pygame.draw.rect(target, (205, 208, 214), cr, border_radius=6)
        target.blit(self.f32.render("×", FONT_ANTIALIAS, MUTED), (rect.right - 36, rect.y + 4))

    def _draw_chrome(self, target):
        pygame.draw.rect(target, CHROME_BG, (0, 0, WIN_W, CHROME_H))
        pygame.draw.rect(target, (250, 250, 252), (0, 48, WIN_W, CHROME_H - 48))
        self._draw_tab(target, TAB, "NTHU Online Judge", self.tab == "oj")
        if self.newtab:
            self._draw_tab(target, NEW_TAB, NEWTAB_TITLE, self.tab == "new")
        plus = self._plus_rect()
        if self.note is None and plus.collidepoint(self.mouse):
            pygame.draw.rect(target, (205, 208, 214), plus, border_radius=8)
        p = self.f32.render("+", FONT_ANTIALIAS, DARK if plus.collidepoint(self.mouse) else MUTED)
        target.blit(p, p.get_rect(center=plus.center))
        for i, b in enumerate(WIN_BTNS):                     # － □ ×
            if b.collidepoint(self.mouse) and self.note is None:
                pygame.draw.rect(target, (232, 17, 35) if i == 2 else (205, 208, 214), b, border_radius=4)
            c, color = b.center, (255, 255, 255) if i == 2 and b.collidepoint(self.mouse) else DARK
            if i == 0:
                pygame.draw.line(target, color, (c[0] - 9, c[1]), (c[0] + 9, c[1]), 2)
            elif i == 1:
                pygame.draw.rect(target, color, (c[0] - 8, c[1] - 8, 16, 16), 2)
            else:
                pygame.draw.line(target, color, (c[0] - 8, c[1] - 8), (c[0] + 8, c[1] + 8), 2)
                pygame.draw.line(target, color, (c[0] + 8, c[1] - 8), (c[0] - 8, c[1] + 8), 2)
        pygame.draw.rect(target, (236, 238, 242), URL_BAR, border_radius=18)
        if self.url is not None:
            self._draw_url_input(target)
            return
        if self.tab == "new":
            target.blit(self.f32.render(NEWTAB_PLACEHOLDER, FONT_ANTIALIAS, MUTED), (URL_BAR.x + 24, URL_BAR.y + 2))
            return
        path = self._page_url().split(OJ_HOST + "/", 1)[1]
        x, y = URL_BAR.x + 24, URL_BAR.y + 2
        host = self.f32.render(OJ_HOST, FONT_ANTIALIAS, DARK)
        target.blit(self.f32.render("https://", FONT_ANTIALIAS, MUTED), (x, y))
        x += self.f32.size("https://")[0]
        target.blit(host, (x, y))
        x += host.get_width()
        target.blit(self.f32.render("/" + path, FONT_ANTIALIAS, MUTED), (x, y))

    def _draw_newtab(self, target):
        """新分頁：中間一個搜尋框（內容跟網址列同步）；送出過的一般文字顯示「考場網路已封鎖」。"""
        pygame.draw.rect(target, (255, 255, 255), (0, CHROME_H, WIN_W, WIN_H - CHROME_H))
        logo = self.f48.render("Search", FONT_ANTIALIAS, (120, 130, 150))
        target.blit(logo, logo.get_rect(midbottom=(WIN_W // 2, SEARCH_BOX.y - 40)))
        focused = self.url is not None
        pygame.draw.rect(target, (255, 255, 255), SEARCH_BOX, border_radius=33)
        pygame.draw.rect(target, (102, 175, 233) if focused else BORDER, SEARCH_BOX, 3, border_radius=33)
        text = self.url or ""
        prev_clip = target.get_clip()
        target.set_clip(SEARCH_BOX.inflate(-60, 0))
        x = SEARCH_BOX.x + 36 - max(0, self.f32.size(text[:self.url_cur])[0] - (SEARCH_BOX.w - 90))
        y = SEARCH_BOX.centery - self.f32.get_height() // 2
        if text:
            target.blit(self.f32.render(text, FONT_ANTIALIAS, DARK), (x, y))
        else:
            target.blit(self.f32.render(NEWTAB_PLACEHOLDER, FONT_ANTIALIAS, MUTED), (SEARCH_BOX.x + 36, y))
        if focused and self.blink < 550:
            cx = x + self.f32.size(text[:self.url_cur])[0]
            pygame.draw.line(target, DARK, (cx, y + 2), (cx, y + self.f32.get_height() - 2), 2)
        target.set_clip(prev_clip)
        if self.blocked:
            big = self.f48.render(NEWTAB_BLOCKED[0], FONT_ANTIALIAS, NA_FG)
            target.blit(big, big.get_rect(midtop=(WIN_W // 2, SEARCH_BOX.bottom + 60)))
            small = self.f32.render(f"{NEWTAB_BLOCKED[1]}：{self.blocked[:40]}", FONT_ANTIALIAS, MUTED)
            target.blit(small, small.get_rect(midtop=(WIN_W // 2, SEARCH_BOX.bottom + 130)))

    def _draw_url_input(self, target):
        pygame.draw.rect(target, (255, 255, 255), URL_BAR, border_radius=18)
        pygame.draw.rect(target, (102, 175, 233), URL_BAR, 3, border_radius=18)
        x, y = URL_BAR.x + 24 - self._url_scroll(), URL_BAR.y + 2
        prev_clip = target.get_clip()
        target.set_clip(URL_BAR.inflate(-40, 0))
        if self.url_all and self.url:
            pygame.draw.rect(target, (180, 215, 255), (x, y + 2, self.f32.size(self.url)[0], URL_BAR.h - 8))
        target.blit(self.f32.render(self.url, FONT_ANTIALIAS, DARK), (x, y))
        if not self.url_all and self.blink < 550:
            cx = x + self.f32.size(self.url[:self.url_cur])[0]
            pygame.draw.rect(target, DARK, (cx, y + 4, 2, URL_BAR.h - 12))
        target.set_clip(prev_clip)

    def _draw_nav(self, target):
        pygame.draw.rect(target, NAV_BG, NAV)
        pygame.draw.line(target, (12, 32, 70), NAV.bottomleft, NAV.bottomright, 3)
        r = self.nav_rects
        hov = lambda name: r[name].collidepoint(self.mouse) and self.note is None
        target.blit(self.f48.render("NTHU Online Judge", FONT_ANTIALIAS,
                                    NAV_HOVER if hov("brand") else (255, 255, 255)), r["brand"])
        active = {"contest": "Contest", "submit": "Submit", "status": "Status"}.get(self.page)
        for name in ("Contest", "Problem", "Submit", "Status", "Search Site"):
            if name == active:
                pygame.draw.rect(target, (14, 36, 78), r[name])
            elif hov(name):
                pygame.draw.rect(target, (40, 74, 132), r[name])
            t = self.f32.render(name, FONT_ANTIALIAS, NAV_HOVER if hov(name) or name == active else NAV_TEXT)
            target.blit(t, t.get_rect(center=r[name].center))
        right = ["user", "Logout"] if self.logged_in else ["Login"]
        for name in right:
            label = self.user if name == "user" else name
            if name != "user" and hov(name):
                pygame.draw.rect(target, (40, 74, 132), r[name])
            t = self.f32.render(label, FONT_ANTIALIAS, (255, 230, 150) if name == "user" else NAV_TEXT)
            target.blit(t, t.get_rect(center=r[name].center))

    def _h1(self, target, text, y=H1_Y):
        target.blit(self.f48.render(text, FONT_ANTIALIAS, DARK), (TABLE_X, y))
        pygame.draw.line(target, BORDER, (TABLE_X, y + 66), (TABLE_X + TABLE_W, y + 66), 2)

    def _button(self, target, rect, text, color=BLUE, hover=BLUE_HOVER):
        h = rect.collidepoint(self.mouse) and self.note is None
        pygame.draw.rect(target, hover if h else color, rect, border_radius=6)
        t = self.f32.render(text, FONT_ANTIALIAS, (255, 255, 255))
        target.blit(t, t.get_rect(center=rect.center))

    def _draw_login(self, target):
        p = LOGIN_PANEL
        pygame.draw.rect(target, (255, 255, 255), p, border_radius=6)
        pygame.draw.rect(target, (190, 210, 230), p, 2, border_radius=6)
        head = pygame.Rect(p.x, p.y, p.w, 66)
        pygame.draw.rect(target, BLUE, head, border_top_left_radius=6, border_top_right_radius=6)
        target.blit(self.f32.render("Login", FONT_ANTIALIAS, (255, 255, 255)), (p.x + 30, p.y + 17))
        for label, box, field in (("Username", USER_BOX, "user"), ("Password", PASS_BOX, "pass")):
            t = self.f32.render(label, FONT_ANTIALIAS, DARK)
            target.blit(t, t.get_rect(midright=(box.x - 30, box.centery)))
            focused = self.focus == field and self.note is None and self.url is None
            pygame.draw.rect(target, (255, 255, 255), box, border_radius=4)
            pygame.draw.rect(target, (102, 175, 233) if focused else BORDER, box, 3 if focused else 2, border_radius=4)
            shown = self._shown(field)
            target.blit(self.f32.render(shown, FONT_ANTIALIAS, DARK), (box.x + 16, box.y + 14))
            if focused and self.blink < 550:
                x = box.x + 16 + self.f32.size(shown)[0] + 2
                pygame.draw.rect(target, DARK, (x, box.y + 12, 3, box.h - 24))
        self._button(target, LOGIN_BTN, "Submit")
        from scenes.dialogue_scene import render_fit        # 英文較長：不要超出白色卡片
        if self.login_error:
            t = render_fit(self.login_error, 32, NA_FG, p.right - 30 - (LOGIN_BTN.right + 30), max_lines=2,
                           max_h=LOGIN_BTN.h + 20, align="left")
            target.blit(t, t.get_rect(midleft=(LOGIN_BTN.right + 30, LOGIN_BTN.centery)))
        t = render_fit("Tab 切換欄位，Enter 送出", 32, MUTED, p.w - 60, max_lines=1)
        target.blit(t, t.get_rect(midtop=(p.centerx, p.bottom - 60)))

    def _contest_row_rect(self, i):
        return pygame.Rect(TABLE_X, CONTEST_TOP + ROW_H * (i + 1), TABLE_W, ROW_H)

    def _draw_contest(self, target):
        self._h1(target, "Contest")
        cols = [("#", 70), ("Contest", 470), ("Problem", 560), ("Deadline", 380)]
        head = pygame.Rect(TABLE_X, CONTEST_TOP, TABLE_W, ROW_H)
        pygame.draw.rect(target, (232, 236, 242), head)
        x = TABLE_X
        for name, w in cols:
            target.blit(self.f32.render(name, FONT_ANTIALIAS, DARK), (x + 16, head.y + 16))
            x += w
        for i, row in enumerate(self.rows):
            rr = self._contest_row_rect(i)
            hov = rr.collidepoint(self.mouse) and self.note is None
            pygame.draw.rect(target, (232, 241, 252) if hov else ((255, 255, 255) if i % 2 == 0 else (249, 249, 249)), rr)
            pygame.draw.line(target, BORDER, rr.bottomleft, rr.bottomright, 1)
            cells = [str(i + 1), row["contest"], f'{row["pid"]} - {row["title"]}', row["deadline"]]
            x = TABLE_X
            for (name, w), text in zip(cols, cells):
                color = LINK if name in ("Contest", "Problem") else DARK
                t = self.f32.render(text, FONT_ANTIALIAS, color)
                target.blit(t, (x + 16, rr.y + 16))
                if name == "Problem" and hov:
                    pygame.draw.line(target, LINK, (x + 16, rr.y + 50), (x + 16 + t.get_width(), rr.y + 50), 2)
                x += w
        pygame.draw.rect(target, BORDER, (TABLE_X, CONTEST_TOP, TABLE_W, ROW_H * (len(self.rows) + 1)), 2)

    def _draw_submit(self, target):
        target.blit(self.f48.render(f"Submit Code {self.pid} - {self.problem['title']}",
                                    FONT_ANTIALIAS, DARK), (EDITOR.x, CONTENT.y + 12))
        t = self.f32.render("Problem ID", FONT_ANTIALIAS, DARK)
        target.blit(t, t.get_rect(midright=(PID_BOX.x - 20, PID_BOX.centery)))
        pygame.draw.rect(target, (238, 238, 238), PID_BOX, border_radius=4)
        pygame.draw.rect(target, BORDER, PID_BOX, 2, border_radius=4)
        target.blit(self.f32.render(self.pid, FONT_ANTIALIAS, DARK), (PID_BOX.x + 14, PID_BOX.y + 8))
        t = self.f32.render("Language", FONT_ANTIALIAS, DARK)
        target.blit(t, t.get_rect(midright=(LANG_BOX.x - 20, LANG_BOX.centery)))
        pygame.draw.rect(target, (255, 255, 255), LANG_BOX, border_radius=4)
        pygame.draw.rect(target, BORDER, LANG_BOX, 2, border_radius=4)
        target.blit(self.f32.render("Python 3", FONT_ANTIALIAS, DARK), (LANG_BOX.x + 14, LANG_BOX.y + 8))
        cx, cy = LANG_BOX.right - 26, LANG_BOX.centery
        pygame.draw.polygon(target, DARK, [(cx - 9, cy - 5), (cx + 9, cy - 5), (cx, cy + 6)])
        target.blit(self.f32.render("Compiler: Python 3.13", FONT_ANTIALIAS, MUTED),
                    (LANG_BOX.right + 40, LANG_BOX.y + 8))
        hint = self.problem["bug_note"]
        target.blit(self.f32.render(hint, FONT_ANTIALIAS, (200, 90, 20)), (EDITOR.x, EDITOR.y - 38))
        self.editor.draw(target, self.f32, self.note is None and self.url is None and self.blink < 550)
        self._button(target, SUBMIT_BTN, "Submit")
        self._button(target, RESET_BTN, "還原預設程式", (150, 150, 150), (120, 120, 120))

    def _draw_status(self, target):
        self._h1(target, "Status")
        if self._can_go_back():
            self._button(target, BACK_BTN, "← 回到 Submit Code 繼續修改", (217, 83, 79), (190, 60, 56))
        x0, y = STATUS_X, STATUS_TOP
        total_w = sum(w for _, w in STATUS_COLS)
        pygame.draw.rect(target, (232, 236, 242), (x0, y, total_w, STATUS_ROW_H))
        x = x0
        for name, w in STATUS_COLS:
            target.blit(self.f32.render(name, FONT_ANTIALIAS, DARK), (x + 14, y + 9))
            x += w
        max_rows = (CONTENT.bottom - 20 - (y + STATUS_ROW_H)) // STATUS_ROW_H
        for row in self.status[:max_rows]:
            y += STATUS_ROW_H
            if row["ok"] is None:
                bg, fg = JUDGE_BG, JUDGE_FG
            else:
                bg, fg = (AC_BG, AC_FG) if row["ok"] else (NA_BG, NA_FG)
            pygame.draw.rect(target, bg, (x0, y, total_w, STATUS_ROW_H))
            if row.get("mine"):
                pygame.draw.rect(target, fg, (x0, y, 8, STATUS_ROW_H))
            pygame.draw.line(target, (255, 255, 255), (x0, y), (x0 + total_w, y), 2)
            cells = [str(row["sid"]), row["time"].strftime("%Y-%m-%d %H:%M:%S"), row["user"],
                     _PROBLEM_NAMES.get(row["pid"], row["pid"]), row["label"], row["lang"]]
            x = x0
            for (name, w), text in zip(STATUS_COLS, cells):
                color = fg if name == "Status" else (LINK if name in ("Problem", "Source") else DARK)
                while self.f32.size(text)[0] > w - 24 and len(text) > 4:     # 太長就截斷
                    text = text[:-2] + "…"
                target.blit(self.f32.render(text, FONT_ANTIALIAS, color), (x + 14, y + 9))
                x += w

    def _draw_ta(self, target):
        """右下角助教：解鎖過提示後一直在；氣泡顯示中畫完整提示，否則只在頭像上標「提示」。"""
        if not self.hint_level:
            return
        if self.hint_ms:
            _draw_ta_hint(target, self.f32, self._hint_text(), self.hint_ms, TA_RECT, TA_BUBBLE)
            return
        _draw_ta_portrait(target, self.f32, TA_RECT)
        hov = TA_RECT.collidepoint(self.mouse) and self.note is None
        tag = self.f32.render(f"看提示 {self.hint_level}/3", FONT_ANTIALIAS, (60, 40, 30))
        tr = tag.get_rect(midbottom=(TA_RECT.centerx, TA_RECT.top + 4))
        tr.right = min(tr.right, WIN_W - 24)
        _panel(target, tr.inflate(20, 10), (255, 236, 160, 240) if hov else (245, 232, 196, 230),
               (60, 40, 30), 3, 10)
        target.blit(tag, tr)

    def _draw_toast(self, target):
        text, style, ms = self.toast
        bg, fg, border = TOAST_STYLE[style]
        t = self.f32.render(text, FONT_ANTIALIAS, fg)
        r = t.get_rect().inflate(60, 28)
        r.topright = (WIN_W - 14, NAV.bottom + 8)                  # 視窗右上角，避開各頁標題與按鈕
        layer = pygame.Surface(r.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, bg, layer.get_rect(), border_radius=8)
        pygame.draw.rect(layer, border, layer.get_rect(), 3, border_radius=8)
        layer.blit(t, t.get_rect(center=layer.get_rect().center))
        layer.set_alpha(min(255, int(255 * ms / 300)))
        target.blit(layer, r)

    def _draw_hud(self, target):
        """桌面工作列：「查看紙條」、OJ 視窗的工作列按鈕、目前該做什麼的提示。"""
        pygame.draw.rect(target, (24, 26, 34), HUD)
        pygame.draw.line(target, (60, 66, 84), HUD.topleft, HUD.topright, 2)
        task = TASK_BTN
        hov = task.collidepoint(self.vmouse) and self.note is None and self.popup is None
        pygame.draw.rect(target, (70, 78, 100) if hov else ((40, 44, 58) if self.minimized else (52, 58, 76)),
                         task, border_radius=8)
        if self.minimized:                                       # 縮著：底線變短變暗（跟 Windows 一樣）
            pygame.draw.line(target, (110, 120, 150), (task.centerx - 24, task.bottom - 3),
                             (task.centerx + 24, task.bottom - 3), 3)
        else:
            pygame.draw.line(target, (120, 170, 255), (task.x + 16, task.bottom - 3), (task.right - 16, task.bottom - 3), 3)
        icon = pygame.Rect(task.x + TASK_ICON_X, task.centery - TASK_ICON_W // 2, TASK_ICON_W, TASK_ICON_W)
        pygame.draw.rect(target, NAV_BG, icon, border_radius=4)
        target.blit(self.f16.render("OJ", FONT_ANTIALIAS, (255, 255, 255)), (icon.x + 3, icon.y + 3))
        label = self.f32.render(TASK_LABEL, FONT_ANTIALIAS, (220, 220, 220))
        target.blit(label, label.get_rect(midleft=(icon.right + TASK_ICON_GAP, task.centery)))
        h = NOTE_BTN.collidepoint(self.vmouse) and self.note is None
        _panel(target, NOTE_BTN, (245, 232, 196, 245), (255, 230, 150) if h else (60, 40, 30), 4, 12)
        t = self.f32.render("查看紙條", FONT_ANTIALIAS, (60, 40, 30))
        target.blit(t, t.get_rect(center=NOTE_BTN.center))
        hint = {
            "login": "照紙條上的帳號密碼登入 OJ",
            "contest": "找出跟「神秘檔案」有關的題目",
            "submit": "點程式碼修改（Ctrl+A 全選可整份重寫），改好再按 Submit",
            "status": "等判題結果……" if self.judging else ("All Accepted！" if self.ac_hold is not None
                                                          else "看看判題結果"),
        }[self.page]
        if self.minimized:
            hint = MIN_HINT
        from scenes.dialogue_scene import render_fit
        left, right = task.right + 24, HUD.right - 24          # 提示只能放在工作列按鈕右邊、畫面右緣之內
        t = render_fit(hint, 32, (220, 220, 220), right - left, max_lines=1)
        r = t.get_rect(center=(HUD.centerx + 120, HUD.centery))
        r.left = max(r.left, left)
        r.right = min(r.right, right)
        target.blit(t, r)
