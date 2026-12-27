"""成就系統（Achievement System）：成就定義、JSON 本地存檔、統計追蹤與 Steam 風格滑入通知。

擴充新成就：
    只要在 ACHIEVEMENT_DEFS 新增一筆 dict，並在對應遊戲事件呼叫 unlock("<id>") 即可。

用法：
    import achievements
    achievements.unlock("exam_trash")    # 解鎖指定成就（已解鎖過不會重複觸發）
    achievements.get_all()             # 取得所有成就清單（含 unlocked 狀態）
"""
from collections import deque
import json
from pathlib import Path

import pygame

from scenes import sfx

# ---------------- 路徑與設定 ----------------
BASE_DIR = Path(__file__).resolve().parent
SAVE_PATH = BASE_DIR / "save_achievements.json"

SCREEN_W, SCREEN_H = 1920, 1080

# 統一成就定義表（日後新增成就直接在此擴充）
#   成就列表只顯示名稱與說明，不顯示觸發條件（觸發條件寫在下面註解）
ACHIEVEMENT_DEFS = [
    {
        # 抵達 TLE 結局時解鎖（main.py）
        "id": "ta_no_empathy",
        "title": "程設一助教沒有同理心",
        "description": "在上機關卡出現 3 次TLE失敗",
    },
    {
        # 上機考 NTHU OJ 登入頁，帳號或密碼輸入 SQL Injection 字串並按 Submit 時解鎖（nthu_oj.run_oj）
        "id": "good_hacker",
        "title": "我們是好駭客",
        "description": "試圖對 NTHU OJ 使用 SQL Injection，資安倫理 100 分！",
    },
    {
        # 上機考 NTHU OJ：在網址列輸入 OJ 以外的網址並按 Enter 時解鎖（nthu_oj.run_oj）
        "id": "cheat_attempt",
        "title": "作弊未遂",
        "description": "不評價，回頭是岸",
    },
    {
        # 上機考 NTHU OJ：把 OJ 視窗拖開、露出後面盯著你的助教（Jump Scare）時解鎖（nthu_oj.run_oj）
        "id": "focus_on_exam",
        "title": "好好寫上機考",
        "description": "拖開視窗偷看桌面，結果被後面的助教抓包了！",
    },
    {
        # 上機考 NTHU OJ：把 OJ 視窗拖到桌面的資源回收筒上放開時解鎖（nthu_oj.run_oj）
        "id": "exam_trash",
        "title": "上機考垃圾",
        "description": "直接把整個上機考視窗丟進垃圾桶，太狠了！",
    },
    {
        # 校園大地圖大草坪的音遊彩蛋過關時解鎖（rhythm_game.play_nailong_event）
        "id": "real_nailong",
        "title": "我才是奶龍",
        "description": "在大草地擊敗了冒牌貨，證明了誰才是真正的奶龍！",
    },
    {
        # 大草坪音遊 Hard 難度命中率 100%（全部 PERFECT）時解鎖（rhythm_game.run_rhythm）
        "id": "rhythm_master",
        "title": "音遊大師",
        "description": "在奶龍音遊 Hard 難度中獲得 100% 命中率",
    },
    {
        # 化學館華容道最後 30 秒，點到沿著畫面邊緣散步的小助教時解鎖（alchemy_scene.run_alchemy）
        "id": "ta_mercy",
        "title": "你太菜了",
        "description": "在華容道最後 30 秒抓到邊緣散步的助教，被嘲諷完還幫你解完了！",
    },
    {
        # 這一局把 4 句漁夫語音（sfx.FISHERMAN_SOUNDS）都聽過時解鎖（sfx 播放漁夫語音時檢查）
        "id": "fisherman_classic",
        "title": "高中經典文化教材",
        "description": "把漁夫的每一句經典語音都聽過一遍！",
    },
    {
        # 舊紙地圖（一筆畫）按下「什麼是 Euler path？」時解鎖（euler_map.run_euler_map）
        "id": "discrete_math",
        "title": "好好上離散",
        "description": "在舊紙地圖上查了什麼是 Euler path",
    },
        {
        # 舊紙地圖（一筆畫）把其他地點全部指錯過一次後，才指出正確地點時解鎖（euler_map.run_euler_map）
        "id": "brute_force",
        "title": "窮舉法",
        "description": "Euler Trail試過所有地點後才找到正確地點",
    },
    {
        # 校園大地圖綜四門口的「黑板前自拍」三組字都拍到時解鎖（blackboard_photo.play_blackboard_photo）
        "id": "big_curve",
        "title": "大調分",
        "description": "在綜四的黑板前，把黑板上的字全部拍了下來",
    },
]

# Steam 風格右側滑入通知（Toast）外觀與時間設定
TOAST_W, TOAST_H = 560, 136
TOAST_MARGIN_RIGHT = 32
TOAST_MARGIN_BOTTOM = 36
SLIDE_IN_MS = 380
HOLD_MS = 3500                # 停留 3.5 秒（3~4 秒）
SLIDE_OUT_MS = 380
TOAST_TOTAL_MS = SLIDE_IN_MS + HOLD_MS + SLIDE_OUT_MS

TOAST_BG = (22, 28, 40, 242)
TOAST_BORDER = (255, 210, 95)
TOAST_HEADER_COLOR = (255, 215, 105)
TOAST_TITLE_COLOR = (255, 255, 255)
TOAST_BADGE_BG = (45, 38, 22, 255)
# --------------------------------------------

_unlocked = set()
_stats = {"tle_count": 0}
_toast_queue = deque()
_active_toast = None          # {"achievement": dict, "start_ms": int, "card": Surface}
_fonts = {}


def _load():
    """從本地 JSON 存檔載入已解鎖成就與統計資料。"""
    global _unlocked, _stats
    _unlocked = set()
    _stats = {"tle_count": 0}
    if not SAVE_PATH.exists():
        return
    try:
        with open(SAVE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            valid_ids = {a["id"] for a in ACHIEVEMENT_DEFS}
            _unlocked = {aid for aid in data.get("unlocked", []) if aid in valid_ids}
            raw_stats = data.get("stats", {})
            if isinstance(raw_stats, dict):
                _stats.update(raw_stats)
    except (OSError, ValueError) as e:
        print(f"[achievements] 讀取存檔失敗（將使用預設狀態）：{e}")


def _save():
    """將已解鎖成就與統計資料寫入本地 JSON 存檔。"""
    payload = {
        "unlocked": sorted(_unlocked),
        "stats": _stats,
    }
    try:
        with open(SAVE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"[achievements] 寫入存檔失敗：{e}")


def get_all():
    """回傳所有成就的清單（每筆包含 id, title, description, hint, unlocked 等欄位）。"""
    out = []
    for item in ACHIEVEMENT_DEFS:
        entry = dict(item)
        entry["unlocked"] = item["id"] in _unlocked
        stat_key = item.get("target_stat")
        if stat_key:
            entry["progress"] = int(_stats.get(stat_key, 0))
        out.append(entry)
    return out


def get_stats():
    """回傳目前累計統計資料的複本。"""
    return dict(_stats)


def add_stat(key, amount=1):
    """累加統計（例如 tle_count：任何關卡出現 TLE 一次 +1），立即存檔，回傳新的值。"""
    _stats[key] = int(_stats.get(key, 0)) + amount
    _save()
    return _stats[key]


def is_unlocked(achievement_id):
    return achievement_id in _unlocked


def _find_def(achievement_id):
    for item in ACHIEVEMENT_DEFS:
        if item["id"] == achievement_id:
            return item
    return None


def reset_all():
    """清除所有成就與統計（設定面板的「還原所有遊戲進度」），並覆寫存檔。"""
    global _unlocked, _stats, _active_toast
    _unlocked = set()
    _stats = {"tle_count": 0}
    _toast_queue.clear()
    _active_toast = None
    _save()


def unlock(achievement_id, renotify=False):
    """解鎖指定成就；若為首次解鎖則存檔並排入通知佇列，回傳 True；已解鎖或無效則回傳 False。

    renotify=True：已經解鎖過時不再存檔，但還是再跳一次通知（彩蛋型成就用，讓玩家每次觸發都看得到回饋）；
    同一個成就的通知正在顯示或已在佇列中時不會重複排入。
    """
    ach = _find_def(achievement_id)
    if ach is None:
        return False
    if achievement_id in _unlocked:
        if renotify and not _toast_pending(achievement_id):
            _toast_queue.append(dict(ach))
        return False
    _unlocked.add(achievement_id)
    _save()
    _toast_queue.append(dict(ach))
    print(f"[achievements] 解鎖成就：{ach['title']} ({achievement_id})")
    return True


def _toast_pending(achievement_id):
    if _active_toast is not None and _active_toast["achievement"]["id"] == achievement_id:
        return True
    return any(a["id"] == achievement_id for a in _toast_queue)


# ---------------- 圖示與通知繪製 ----------------
def draw_trophy_icon(surface, rect, unlocked=True):
    """在指定 rect 內繪製精緻的獎盃（已解鎖）或鎖頭（未解鎖）徽章圖示。"""
    cx, cy = rect.centerx, rect.centery
    if unlocked:
        gold = (255, 212, 82)
        gold_hi = (255, 240, 165)
        gold_dark = (185, 132, 32)
        # 底座
        pygame.draw.rect(surface, gold_dark, (cx - 22, cy + 24, 44, 9), border_radius=3)
        pygame.draw.rect(surface, gold, (cx - 16, cy + 17, 32, 8), border_radius=2)
        # 盃柱
        pygame.draw.rect(surface, gold_dark, (cx - 5, cy + 4, 10, 14))
        # 兩側耳把
        pygame.draw.arc(surface, gold, (cx - 32, cy - 22, 20, 26), 1.4, 4.9, 4)
        pygame.draw.arc(surface, gold, (cx + 12, cy - 22, 20, 26), -1.7, 1.7, 4)
        # 盃身
        cup_pts = [
            (cx - 20, cy - 26),
            (cx + 20, cy - 26),
            (cx + 15, cy + 2),
            (cx + 6, cy + 8),
            (cx - 6, cy + 8),
            (cx - 15, cy + 2),
        ]
        pygame.draw.polygon(surface, gold, cup_pts)
        pygame.draw.polygon(surface, gold_dark, cup_pts, 3)
        # 高光與小星點
        pygame.draw.line(surface, gold_hi, (cx - 13, cy - 21), (cx - 10, cy - 3), 3)
        pygame.draw.circle(surface, gold_hi, (cx + 2, cy - 12), 4)
    else:
        gray = (125, 130, 145)
        gray_dark = (75, 80, 92)
        # 鎖環
        pygame.draw.arc(surface, gray, (cx - 15, cy - 26, 30, 32), 0, 3.1416, 5)
        pygame.draw.line(surface, gray, (cx - 15, cy - 10), (cx - 15, cy - 2), 5)
        pygame.draw.line(surface, gray, (cx + 15, cy - 10), (cx + 15, cy - 2), 5)
        # 鎖身
        body = pygame.Rect(cx - 21, cy - 4, 42, 32)
        pygame.draw.rect(surface, gray, body, border_radius=6)
        pygame.draw.rect(surface, gray_dark, body, 3, border_radius=6)
        # 鑰匙孔
        pygame.draw.circle(surface, gray_dark, (cx, cy + 9), 5)
        pygame.draw.rect(surface, gray_dark, (cx - 2, cy + 12, 4, 8))


def _get_font(size):
    if size not in _fonts:
        from scenes.dialogue_scene import _make_font
        _fonts[size] = _make_font(size)
    return _fonts[size]


def _build_toast_card(ach):
    """預先繪製一張 Steam 風格成就通知卡（TOAST_W x TOAST_H）。"""
    card = pygame.Surface((TOAST_W, TOAST_H), pygame.SRCALPHA)
    r = card.get_rect()
    pygame.draw.rect(card, TOAST_BG, r, border_radius=14)
    # 頂部金色亮條
    pygame.draw.rect(card, TOAST_BORDER, (0, 0, TOAST_W, 6),
                     border_top_left_radius=14, border_top_right_radius=14)
    pygame.draw.rect(card, TOAST_BORDER, r, 3, border_radius=14)

    # 左側獎盃徽章方塊
    badge = pygame.Rect(20, (TOAST_H - 92) // 2 + 2, 92, 92)
    pygame.draw.rect(card, TOAST_BADGE_BG, badge, border_radius=12)
    pygame.draw.rect(card, TOAST_BORDER, badge, 3, border_radius=12)
    draw_trophy_icon(card, badge, unlocked=True)

    # 右側文字：「成就解鎖！」 + 成就名稱
    header_font = _get_font(32)
    header = header_font.render("成就解鎖！", False, TOAST_HEADER_COLOR)
    text_x = badge.right + 24
    max_w = TOAST_W - text_x - 20
    from scenes.dialogue_scene import render_fit       # 名稱太長：先換兩行，再縮字（英文名稱較長）
    title = render_fit(ach["title"], 48, TOAST_TITLE_COLOR, max_w, max_lines=2,
                       max_h=TOAST_H - 66 - 10, align="left")
    card.blit(header, (text_x, 22))
    card.blit(title, (text_x, 66 + (TOAST_H - 76 - title.get_height()) // 2))
    return card


def _start_next_toast(now_ms):
    global _active_toast
    if _active_toast is not None or not _toast_queue:
        return
    ach = _toast_queue.popleft()
    _active_toast = {
        "achievement": ach,
        "start_ms": now_ms,
        "card": _build_toast_card(ach),
    }
    sfx.play_achievement_sound()


def draw_overlay(screen, scale, offset):
    """在實際視窗上繪製右側滑入的成就通知（由 dialogue_scene._present 統一呼叫）。"""
    global _active_toast
    if not pygame.get_init():
        return
    now_ms = pygame.time.get_ticks()
    if _active_toast is None:
        if not _toast_queue:
            return
        _start_next_toast(now_ms)
        if _active_toast is None:
            return

    elapsed = now_ms - _active_toast["start_ms"]
    if elapsed >= TOAST_TOTAL_MS:
        _active_toast = None
        _start_next_toast(now_ms)
        if _active_toast is None:
            return
        elapsed = 0

    # 計算滑入／停留／滑出進度（0 = 藏在右側外，1 = 完全展開）
    if elapsed < SLIDE_IN_MS:
        t = elapsed / SLIDE_IN_MS
        progress = 1.0 - (1.0 - t) ** 3            # ease-out cubic
    elif elapsed < SLIDE_IN_MS + HOLD_MS:
        progress = 1.0
    else:
        t = (elapsed - SLIDE_IN_MS - HOLD_MS) / SLIDE_OUT_MS
        progress = max(0.0, 1.0 - t ** 3)          # ease-in cubic

    hidden_x = SCREEN_W + 10
    shown_x = SCREEN_W - TOAST_W - TOAST_MARGIN_RIGHT
    vx = hidden_x + (shown_x - hidden_x) * progress
    vy = SCREEN_H - TOAST_H - TOAST_MARGIN_BOTTOM

    card = _active_toast["card"]
    if scale != 1:
        draw_surf = pygame.transform.smoothscale(
            card, (max(1, int(TOAST_W * scale)), max(1, int(TOAST_H * scale))))
    else:
        draw_surf = card

    # 裁切在遊戲有效畫面（Letterbox 內），避免通知露到右側黑邊外
    clip_rect = pygame.Rect(
        offset[0], offset[1],
        max(1, int(SCREEN_W * scale)), max(1, int(SCREEN_H * scale)),
    )
    prev_clip = screen.get_clip()
    screen.set_clip(clip_rect)
    screen.blit(draw_surf, (int(offset[0] + vx * scale), int(offset[1] + vy * scale)))
    screen.set_clip(prev_clip)


# 模組載入時自動讀取本地存檔
_load()