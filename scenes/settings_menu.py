"""左上角齒輪「設定」：語言（中文 / English）、還原所有遊戲進度、難度（Normal / Hard）。

和音量鈕、劇情進度、回到標題一樣由 dialogue_scene._present / handle_window_event 呼叫，
標題畫面與遊戲中都能打開（標題畫面的「設定」按鈕也是打開這個面板）。
語言切換立刻生效（之後畫出來的文字都會換）；難度在下一次進入關卡時生效。
「還原所有遊戲進度」要再按一次「確定」才會執行：清掉成就、劇情進度、存檔、紙地圖記號、聽過的漁夫語音，
然後回到標題畫面（面板留著顯示「已還原所有遊戲進度」）。
"""
import pygame

from scenes import home, progress, settings, sfx, volume

# ---------------- 可調整設定 ----------------
ICON_GAME = pygame.Rect(276, 24, 72, 72)      # 遊戲中：在「回到標題」右邊
ICON_TITLE = pygame.Rect(192, 24, 72, 72)     # 標題畫面沒有「回到標題」，往左補位
POPUP_RECT = pygame.Rect(24, 108, 860, 446)
ROW_Y0, ROW_STEP = 104, 96                    # 第一列（語言）距面板頂端多遠、每列間距
RESET_ROW = 1                                 # 「還原所有遊戲進度」在第幾列（語言下面）
RESET_MSG_MS = 3000                           # 還原後成功訊息顯示多久
DANGER_FILL = (120, 30, 30, 240)

BG = (0, 0, 0, 170)
PANEL_BG = (10, 10, 25, 235)
BORDER = (180, 180, 255)
ACCENT = (255, 230, 150)
TEXT = (255, 255, 255)
SUB = (190, 190, 190)
BTN_FILL = (40, 40, 80, 230)
ON_FILL = (120, 90, 20, 245)
HOVER_FILL = (70, 50, 20, 240)
# --------------------------------------------

ROWS = [
    ("lang", "語言 Language", [("zh", "中文"), ("en", "English")]),
    ("difficulty", "難度", [("normal", "Normal"), ("hard", "Hard")]),
]
RESET_LABEL = "遊戲進度"
RESET_TEXT = "還原所有遊戲進度"
RESET_ASK = "確定要清除所有成就與劇情進度嗎？"
RESET_DONE = "已還原所有遊戲進度"

_open = False
_hover = None
_confirm_reset = False
_reset_msg_until = 0
_fonts = {}


def icon_rect():
    return ICON_TITLE if progress.is_on_title() else ICON_GAME


def is_open():
    return _open


def open_panel():
    global _open
    _open = True
    home.close()
    progress.close()
    volume.close()


def close():
    global _open, _confirm_reset
    _open = False
    _confirm_reset = False


def _font(size):
    if size not in _fonts:
        from scenes.dialogue_scene import _make_font
        _fonts[size] = _make_font(size)
    return _fonts[size]


def _row_y(r):
    """第 r 個選項列（ROWS 的索引）的 y；還原列插在 RESET_ROW。"""
    slot = r + (1 if r >= RESET_ROW else 0)
    return POPUP_RECT.top + ROW_Y0 + slot * ROW_STEP


def _option_rects():
    """[(key, value, rect)]"""
    out = []
    for r, (key, _label, opts) in enumerate(ROWS):
        y = _row_y(r)
        for i, (value, _text) in enumerate(opts):
            out.append((key, value, pygame.Rect(POPUP_RECT.left + 330 + i * 250, y, 230, 64)))
    return out


def _reset_rects():
    """還原列的按鈕：{"reset": 一顆長按鈕} 或確認中 {"reset_ok", "reset_cancel"}。"""
    y = POPUP_RECT.top + ROW_Y0 + RESET_ROW * ROW_STEP
    if _confirm_reset:
        return {"reset_ok": pygame.Rect(POPUP_RECT.left + 330, y, 230, 64),
                "reset_cancel": pygame.Rect(POPUP_RECT.left + 580, y, 230, 64)}
    return {"reset": pygame.Rect(POPUP_RECT.left + 330, y, 480, 64)}


def reset_all_progress():
    """清除所有成就與劇情進度（存檔檔一起覆寫／刪除），並重設記憶體裡的狀態。"""
    import achievements
    from scenes import alchemy_scene, euler_map, savegame
    achievements.reset_all()
    savegame.reset_all()
    euler_map.clear_marks()                   # 紙地圖上畫過的記號、試過的地點
    sfx.reset_fisherman_heard()               # 聽過的漁夫語音
    alchemy_scene.new_plan()                  # 華容道盤面與已放上的物品
    progress.set_current(None, on_title=True)


def _current(key):
    return settings.lang() if key == "lang" else settings.difficulty()


def handle_event(event, vpos):
    """點到設定 UI 就吃掉事件、回傳 True。"""
    global _open, _hover, _confirm_reset
    icon = icon_rect()
    if event.type == pygame.MOUSEMOTION:
        _hover = None
        if vpos and icon.collidepoint(vpos):
            _hover = "icon"
        elif vpos and _open:
            for key, value, r in _option_rects():
                if r.collidepoint(vpos):
                    _hover = (key, value)
            for key, r in _reset_rects().items():
                if r.collidepoint(vpos):
                    _hover = key
        return False
    if event.type == pygame.KEYDOWN and _open and event.key == pygame.K_ESCAPE:
        if _confirm_reset:
            _confirm_reset = False
            sfx.play("cancel")
            return True
        close()
        sfx.play("cancel")
        return True
    if event.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) or event.button != 1:
        return False
    in_icon = bool(vpos) and icon.collidepoint(vpos)
    in_popup = _open and bool(vpos) and POPUP_RECT.collidepoint(vpos)
    if event.type == pygame.MOUSEBUTTONUP:
        return in_icon or in_popup
    if in_icon:
        if _open:
            close()
            sfx.play("cancel")
        else:
            open_panel()
            sfx.play("advance")
        return True
    if not _open:
        return False
    others = [volume.ICON_RECT, progress.ICON_RECT] + ([] if progress.is_on_title() else [home.ICON_RECT])
    if vpos and any(r.collidepoint(vpos) for r in others):
        close()                                     # 改點其他按鈕：收起這裡，讓它們處理
        return False
    if not in_popup:
        close()
        return True
    for key, r in _reset_rects().items():
        if r.collidepoint(vpos):
            _click_reset(key)
            return True
    for key, value, r in _option_rects():
        if r.collidepoint(vpos):
            if _current(key) != value:
                (settings.set_lang if key == "lang" else settings.set_difficulty)(value)
                sfx.play("success")
            return True
    return True


def _click_reset(key):
    global _confirm_reset, _reset_msg_until
    if key == "reset":
        _confirm_reset = True
        sfx.play("advance")
    elif key == "reset_cancel":
        _confirm_reset = False
        sfx.play("cancel")
    else:
        _confirm_reset = False
        reset_all_progress()
        _reset_msg_until = pygame.time.get_ticks() + RESET_MSG_MS
        sfx.play("success")
        raise progress.JumpTo("title")        # 回到標題：遊戲中的道具、章節狀態全部重來


def _draw_icon(surf, icon):
    color = ACCENT if _hover == "icon" or _open else TEXT
    box = pygame.Surface(icon.size, pygame.SRCALPHA)
    pygame.draw.rect(box, BG, box.get_rect(), border_radius=14)
    pygame.draw.rect(box, ACCENT if _open else BORDER, box.get_rect(), 3, border_radius=14)
    c = (36, 36)                                    # 齒輪：8 個齒 + 外圈 + 中間的洞
    import math
    for k in range(8):
        a = k * math.pi / 4
        pts = []
        for da, rr in ((-0.22, 18), (-0.16, 25), (0.16, 25), (0.22, 18)):
            pts.append((c[0] + rr * math.cos(a + da), c[1] + rr * math.sin(a + da)))
        pygame.draw.polygon(box, color, pts)
    pygame.draw.circle(box, color, c, 19)
    pygame.draw.circle(box, BG[:3], c, 8)
    surf.blit(box, icon)


def _draw_popup(surf):
    panel = pygame.Surface(POPUP_RECT.size, pygame.SRCALPHA)
    pygame.draw.rect(panel, PANEL_BG, panel.get_rect(), border_radius=16)
    pygame.draw.rect(panel, BORDER, panel.get_rect(), 3, border_radius=16)
    surf.blit(panel, POPUP_RECT)
    title = _font(48).render("設定", False, ACCENT)
    surf.blit(title, (POPUP_RECT.left + 30, POPUP_RECT.top + 20))
    rects = _option_rects()
    from scenes.dialogue_scene import render_fit
    labels = [(_row_y(r), label) for r, (_k, label, _o) in enumerate(ROWS)]
    labels.append((POPUP_RECT.top + ROW_Y0 + RESET_ROW * ROW_STEP, RESET_LABEL))
    for y, label in labels:
        lab = render_fit(label, 32, TEXT, 280, max_lines=2, max_h=64, align="left")
        surf.blit(lab, lab.get_rect(midleft=(POPUP_RECT.left + 36, y + 32)))
    for key, rect in _reset_rects().items():
        hover = _hover == key
        fill = (DANGER_FILL if key == "reset_ok" else HOVER_FILL) if hover else BTN_FILL
        pygame.draw.rect(surf, fill, rect, border_radius=12)
        pygame.draw.rect(surf, ACCENT if hover else BORDER, rect, 3, border_radius=12)
        text = {"reset": RESET_TEXT, "reset_ok": "確定", "reset_cancel": "取消"}[key]
        t = render_fit(text, 32, ACCENT if hover else TEXT, rect.width - 24, max_lines=1)
        surf.blit(t, t.get_rect(center=rect.center))
    for key, value, rect in rects:
        on = _current(key) == value
        hover = _hover == (key, value)
        fill = ON_FILL if on else (HOVER_FILL if hover else BTN_FILL)
        pygame.draw.rect(surf, fill, rect, border_radius=12)
        pygame.draw.rect(surf, ACCENT if on or hover else BORDER, rect, 3, border_radius=12)
        text = dict(dict((k, o) for k, _l, o in ROWS)[key])[value]
        t = render_fit(("● " if on else "") + text, 32, ACCENT if on else TEXT, rect.width - 24, max_lines=1)
        surf.blit(t, t.get_rect(center=rect.center))
    if _confirm_reset:
        msg, color = RESET_ASK, (255, 140, 140)
    elif pygame.time.get_ticks() < _reset_msg_until:
        msg, color = RESET_DONE, (150, 230, 150)
    else:
        msg, color = "難度在下一次進入關卡時生效", SUB
    note = render_fit(msg, 32, color, POPUP_RECT.width - 72, max_lines=1)
    surf.blit(note, (POPUP_RECT.left + 36, POPUP_RECT.bottom - 56))


def draw_overlay(screen, scale, offset):
    icon = icon_rect()
    area = icon.union(POPUP_RECT) if _open else icon
    layer = pygame.Surface((area.right + 4, area.bottom + 4), pygame.SRCALPHA)
    _draw_icon(layer, icon)
    if _open:
        _draw_popup(layer)
    if scale != 1:
        layer = pygame.transform.smoothscale(
            layer, (max(1, int(layer.get_width() * scale)), max(1, int(layer.get_height() * scale))))
    screen.blit(layer, offset)
