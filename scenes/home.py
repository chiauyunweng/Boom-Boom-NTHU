"""左上角的「回到標題」：點房子圖示 → 確認 → 回到標題畫面（標題畫面上不顯示）。

存檔會保留（存檔點在每章開頭），之後可以用「繼續遊戲」從這一章開頭重來。
和音量鈕、劇情進度一樣由 dialogue_scene._present / handle_window_event 呼叫；
確認後丟出 progress.JumpTo("title")，由 main.py 接住回到標題。
"""
import pygame

from scenes import progress, sfx, volume

# ---------------- 可調整設定 ----------------
ICON_RECT = pygame.Rect(192, 24, 72, 72)          # 1920x1080 虛擬座標；左邊是音量鈕、劇情進度
POPUP_RECT = pygame.Rect(24, 108, 760, 250)     # 高一點：英文說明可能要兩行

BG = (0, 0, 0, 170)
PANEL_BG = (10, 10, 25, 230)
BORDER = (180, 180, 255)
ACCENT = (255, 230, 150)
TEXT = (255, 255, 255)
SUB = (190, 190, 190)
WARN = (255, 150, 130)
BTN_FILL = (40, 40, 80, 230)
HOVER_FILL = (70, 50, 20, 240)
# --------------------------------------------

_open = False
_hover = None                 # "icon" / "ok" / "cancel" / None
_fonts = {}


def _visible():
    return not progress.is_on_title()


def close():
    global _open
    _open = False


def _font(size):
    if size not in _fonts:
        from scenes.dialogue_scene import _make_font
        _fonts[size] = _make_font(size)
    return _fonts[size]


def _button_rects():
    y = POPUP_RECT.bottom - 76
    ok = pygame.Rect(POPUP_RECT.right - 360, y, 150, 52)
    cancel = pygame.Rect(POPUP_RECT.right - 190, y, 150, 52)
    return ok, cancel


def handle_event(event, vpos):
    """點到回到標題 UI 就吃掉事件、回傳 True；確認時丟出 progress.JumpTo("title")。"""
    global _open, _hover
    if not _visible():
        _open = False
        return False
    if event.type == pygame.MOUSEMOTION:
        _hover = None
        if vpos and ICON_RECT.collidepoint(vpos):
            _hover = "icon"
        elif vpos and _open:
            ok, cancel = _button_rects()
            _hover = "ok" if ok.collidepoint(vpos) else ("cancel" if cancel.collidepoint(vpos) else None)
        return False
    if event.type == pygame.KEYDOWN and _open and event.key == pygame.K_ESCAPE:
        close()
        sfx.play("cancel")
        return True
    if event.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) or event.button != 1:
        return False
    in_icon = bool(vpos) and ICON_RECT.collidepoint(vpos)
    in_popup = _open and bool(vpos) and POPUP_RECT.collidepoint(vpos)
    if event.type == pygame.MOUSEBUTTONUP:
        return in_icon or in_popup

    if in_icon:
        if _open:
            close()
            sfx.play("cancel")
        else:
            _open = True
            progress.close()
            volume.close()
            sfx.play("advance")
        return True
    if not _open:
        return False
    if vpos and (volume.ICON_RECT.collidepoint(vpos) or progress.ICON_RECT.collidepoint(vpos)):
        close()                                        # 改點其他按鈕：收起這裡，讓它們處理
        return False
    if not in_popup:
        close()
        return True
    ok, cancel = _button_rects()
    if ok.collidepoint(vpos):
        close()
        sfx.play("cancel")
        raise progress.JumpTo("title")
    if cancel.collidepoint(vpos):
        close()
        sfx.play("cancel")
    return True


def _draw_icon(surf):
    color = ACCENT if _hover == "icon" or _open else TEXT
    box = pygame.Surface(ICON_RECT.size, pygame.SRCALPHA)
    pygame.draw.rect(box, BG, box.get_rect(), border_radius=14)
    pygame.draw.rect(box, ACCENT if _open else BORDER, box.get_rect(), 3, border_radius=14)
    # 房子圖示：屋頂三角形 + 屋身 + 門
    pygame.draw.polygon(box, color, [(36, 14), (14, 34), (58, 34)])
    pygame.draw.rect(box, color, (20, 34, 32, 24))
    pygame.draw.rect(box, BG[:3], (31, 42, 10, 16))
    surf.blit(box, ICON_RECT)


def _draw_popup(surf):
    panel = pygame.Surface(POPUP_RECT.size, pygame.SRCALPHA)
    pygame.draw.rect(panel, PANEL_BG, panel.get_rect(), border_radius=16)
    pygame.draw.rect(panel, BORDER, panel.get_rect(), 3, border_radius=16)
    surf.blit(panel, POPUP_RECT)
    title = _font(48).render("回到標題畫面？", False, ACCENT)
    surf.blit(title, (POPUP_RECT.left + 30, POPUP_RECT.top + 20))
    if progress.current() == "opening":
        msg, color = "開場還沒有存檔點，下次要從頭開始。", WARN
    elif progress.current() in progress.ENDINGS or progress.current() is None:
        msg, color = "存檔不受影響。", SUB
    else:
        msg, color = "存檔會保留，下次從這一章的開頭繼續。", SUB
    from scenes.dialogue_scene import render_fit
    text = render_fit(msg, 32, color, POPUP_RECT.width - 60, max_lines=2, max_h=72, align="left")
    surf.blit(text, (POPUP_RECT.left + 30, POPUP_RECT.top + 84))
    for key, rect, label in zip(("ok", "cancel"), _button_rects(), ("確定", "取消")):
        hover = _hover == key
        pygame.draw.rect(surf, HOVER_FILL if hover else BTN_FILL, rect, border_radius=12)
        pygame.draw.rect(surf, ACCENT if hover else BORDER, rect, 3, border_radius=12)
        t = render_fit(label, 32, ACCENT if hover else TEXT, rect.width - 16, max_lines=1)
        surf.blit(t, t.get_rect(center=rect.center))


def draw_overlay(screen, scale, offset):
    if not _visible():
        return
    area = ICON_RECT.union(POPUP_RECT) if _open else ICON_RECT
    layer = pygame.Surface((area.right + 4, area.bottom + 4), pygame.SRCALPHA)
    _draw_icon(layer)
    if _open:
        _draw_popup(layer)
    if scale != 1:
        layer = pygame.transform.smoothscale(
            layer, (max(1, int(layer.get_width() * scale)), max(1, int(layer.get_height() * scale))))
    screen.blit(layer, offset)
