"""左上角的「劇情進度」：點分支圖示展開劇情分支圖，點已過完的章節／結局可以直接跳過去。

    開場 ── 上機考 ── 釣魚 ── 找底片 ── 化學館 ─┬─ 成功結局
              │                        └─ 失敗結局
              └─ TLE結局（上機考失敗達 exam_scene.TLE_ENDING_FAILS 次，目前 3 次）

規則（紀錄來自 savegame.progress.json，永久保存）：
    已過完        顯示名稱，可以點 → 確認後跳過去（章節從開頭開始，結局直接重看）
    目前所在章節  顯示名稱並標「目前位置」（標題畫面上是「存檔位置」）；沒過完就不能點
    其他          顯示「？？？」，不能點

和音量鈕一樣，由 dialogue_scene._present（畫面）與 handle_window_event（事件）呼叫，
所以所有場景、標題畫面都有。跳轉是丟出 JumpTo 例外，由 main.py 接住後切換章節。
"""
import pygame

from scenes import savegame, sfx, volume

# ---------------- 可調整設定 ----------------
ICON_RECT = pygame.Rect(108, 24, 72, 72)          # 1920x1080 虛擬座標；音量鈕在 (24, 24)
PANEL_RECT = pygame.Rect(24, 108, 1400, 430)

NODE_W, NODE_H, NODE_GAP = 170, 72, 40
NODE_PAD = 12                                       # 節點文字左右至少留多少
ENDING_W = 200
GRAPH_Y = 175                                       # 分支圖中線（相對面板）
ENDING_DY = 52                                      # 化學館兩個結局距中線的距離
TLE_DY = 120                                        # TLE 結局在上機考下方多遠

BG = (0, 0, 0, 170)
PANEL_BG = (10, 10, 25, 230)
BORDER = (180, 180, 255)
ACCENT = (255, 230, 150)
TEXT = (255, 255, 255)
DIM = (120, 120, 140)
DONE_FILL = (40, 40, 80, 230)
LOCKED_FILL = (25, 25, 35, 230)
HOVER_FILL = (70, 50, 20, 240)
# --------------------------------------------

ENDINGS = savegame.ENDING_IDS
ALCHEMY_ENDINGS = ["ending_succeed", "ending_failed"]


class JumpTo(Exception):
    """玩家確認跳轉；target 是 savegame.CHAPTERS、ENDINGS 裡的 id，或 "title"（回到標題，見 home.py）。"""

    def __init__(self, target):
        super().__init__(target)
        self.target = target


_open = False
_hover = None                 # 滑鼠所在的節點 id / "icon" / "ok" / "cancel"
_confirm = None               # 等待確認的跳轉目標
_completed = set()
_current = None               # 目前所在章節（main.py 設定）
_on_title = False
_fonts = {}


def set_current(node_id, on_title=False):
    """main.py 在進入每個章節／結局、回到標題時呼叫。"""
    global _current, _on_title, _confirm
    _current, _on_title, _confirm = node_id, on_title, None


def current():
    return _current


def is_on_title():
    return _on_title


def close():
    global _open, _confirm
    _open, _confirm = False, None


def _font(size):
    if size not in _fonts:
        from scenes.dialogue_scene import _make_font
        _fonts[size] = _make_font(size)
    return _fonts[size]


def _node_rects():
    """回傳 {節點 id: Rect}（虛擬座標）。"""
    rects = {}
    x = PANEL_RECT.left + 40
    cy = PANEL_RECT.top + GRAPH_Y
    for cid in savegame.CHAPTERS:
        rects[cid] = pygame.Rect(x, cy - NODE_H // 2, NODE_W, NODE_H)
        x += NODE_W + NODE_GAP
    ex = x - NODE_GAP + 90
    for eid, dy in zip(ALCHEMY_ENDINGS, (-ENDING_DY, ENDING_DY)):
        rects[eid] = pygame.Rect(ex, cy + dy - NODE_H // 2, ENDING_W, NODE_H)
    tle = pygame.Rect(0, 0, ENDING_W, NODE_H)
    tle.center = (rects["exam"].centerx, cy + TLE_DY)
    rects["ending_tle"] = tle
    return rects


def _button_rects():
    y = PANEL_RECT.bottom - 70
    ok = pygame.Rect(PANEL_RECT.right - 360, y, 150, 52)
    cancel = pygame.Rect(PANEL_RECT.right - 190, y, 150, 52)
    return ok, cancel


def _clickable(node_id):
    return node_id in _completed


def _pick(vpos):
    """vpos 底下的東西：節點 id / "ok" / "cancel" / None。"""
    if not vpos:
        return None
    if _confirm:
        ok, cancel = _button_rects()
        if ok.collidepoint(vpos):
            return "ok"
        if cancel.collidepoint(vpos):
            return "cancel"
    for nid, r in _node_rects().items():
        if r.collidepoint(vpos):
            return nid
    return None


def handle_event(event, vpos):
    """點到劇情進度 UI 就吃掉事件、回傳 True；確認跳轉時丟出 JumpTo。"""
    global _open, _hover, _confirm, _completed
    if event.type == pygame.MOUSEMOTION:
        _hover = "icon" if vpos and ICON_RECT.collidepoint(vpos) else (_pick(vpos) if _open else None)
        return False
    if event.type == pygame.KEYDOWN and _open and event.key == pygame.K_ESCAPE:
        if _confirm:
            _confirm = None
        else:
            close()
        sfx.play("cancel")
        return True
    if event.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) or event.button != 1:
        return False
    in_icon = bool(vpos) and ICON_RECT.collidepoint(vpos)
    in_panel = _open and bool(vpos) and PANEL_RECT.collidepoint(vpos)
    if event.type == pygame.MOUSEBUTTONUP:
        return in_icon or in_panel                     # 放開也吃掉，避免遊戲收到半個點擊

    if in_icon:
        if _open:
            close()
            sfx.play("cancel")
        else:
            _open = True
            _completed = savegame.completed()          # 每次展開時重新讀取紀錄
            volume.close()
            from scenes import home                    # 延遲 import：home 也 import 這個模組
            home.close()
            sfx.play("advance")
        return True
    if not _open:
        return False
    if vpos and volume.ICON_RECT.collidepoint(vpos):
        close()                                        # 改點音量鈕：收起這裡，讓音量鈕處理
        return False
    if not in_panel:
        close()                                        # 點面板外面：收起面板，這次點擊不傳給遊戲
        return True

    hit = _pick(vpos)
    if hit == "ok":
        target = _confirm
        close()
        sfx.play("success")
        raise JumpTo(target)
    if hit == "cancel":
        _confirm = None
        sfx.play("cancel")
    elif hit and _clickable(hit):
        _confirm = hit
        sfx.play("advance")
    return True


# ---------------- 繪製 ----------------
def _draw_icon(surf):
    hover = _hover == "icon"
    color = ACCENT if hover or _open else TEXT
    box = pygame.Surface(ICON_RECT.size, pygame.SRCALPHA)
    pygame.draw.rect(box, BG, box.get_rect(), border_radius=14)
    pygame.draw.rect(box, ACCENT if _open else BORDER, box.get_rect(), 3, border_radius=14)
    # 分支圖示：左邊一點，往右分成上下兩點
    a, mid, up, down = (16, 36), (36, 36), (56, 20), (56, 52)
    pygame.draw.line(box, color, a, mid, 4)
    pygame.draw.lines(box, color, False, [up, (44, 20), mid, (44, 52), down], 4)
    for p in (a, up, down):
        pygame.draw.circle(box, color, p, 7)
    surf.blit(box, ICON_RECT)


def _label(node_id):
    return savegame.CHAPTER_NAMES[node_id] if (_clickable(node_id) or node_id == _current) else "？？？"


def _draw_node(surf, node_id, rect, font):
    known = _clickable(node_id) or node_id == _current
    hover = _hover == node_id and _clickable(node_id)
    selected = _confirm == node_id
    fill = HOVER_FILL if hover or selected else (DONE_FILL if known else LOCKED_FILL)
    border = ACCENT if hover or selected or node_id == _current else (BORDER if known else DIM)
    box = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(box, fill, box.get_rect(), border_radius=14)
    pygame.draw.rect(box, border, box.get_rect(), 4 if node_id == _current else 3, border_radius=14)
    from scenes.dialogue_scene import render_fit
    text = render_fit(_label(node_id), 32, ACCENT if hover or selected else (TEXT if known else DIM),
                      rect.width - 2 * NODE_PAD, max_lines=2, max_h=rect.height - 8)   # 英文較長：換兩行／縮字
    box.blit(text, text.get_rect(center=box.get_rect().center))
    surf.blit(box, rect)
    if node_id == _current:
        tag = font.render("● 存檔位置" if _on_title else "● 目前位置", False, ACCENT)
        surf.blit(tag, tag.get_rect(midbottom=(rect.centerx, rect.top - 6)))


def _draw_panel(surf):
    from scenes.dialogue_scene import render_fit
    font = _font(32)
    panel = pygame.Surface(PANEL_RECT.size, pygame.SRCALPHA)
    pygame.draw.rect(panel, PANEL_BG, panel.get_rect(), border_radius=16)
    pygame.draw.rect(panel, BORDER, panel.get_rect(), 3, border_radius=16)
    surf.blit(panel, PANEL_RECT)
    title = _font(48).render("劇情進度", False, ACCENT)
    surf.blit(title, (PANEL_RECT.left + 30, PANEL_RECT.top + 20))

    rects = _node_rects()

    def line_color(node_id):
        return BORDER if (_clickable(node_id) or node_id == _current) else DIM

    chapters = savegame.CHAPTERS
    for a, b in zip(chapters, chapters[1:]):
        pygame.draw.line(surf, line_color(b), rects[a].midright, rects[b].midleft, 4)
    last = rects[chapters[-1]]
    fork_x = (last.right + rects[ALCHEMY_ENDINGS[0]].left) // 2
    pygame.draw.line(surf, line_color(ALCHEMY_ENDINGS[0]), last.midright, (fork_x, last.centery), 4)
    pygame.draw.line(surf, line_color("ending_tle"), rects["exam"].midbottom, rects["ending_tle"].midtop, 4)
    for eid in ALCHEMY_ENDINGS:
        r = rects[eid]
        color = line_color(eid)
        pygame.draw.lines(surf, color, False, [(fork_x, last.centery), (fork_x, r.centery), r.midleft], 4)
    for nid, r in rects.items():
        _draw_node(surf, nid, r, font)

    footer_y = PANEL_RECT.bottom - 50
    if _confirm:
        name = savegame.CHAPTER_NAMES[_confirm]
        if _on_title:
            msg = f"從「{name}」開始？" if _confirm in chapters else f"重看「{name}」？"
        else:
            msg = f"跳到「{name}」？目前的進度會遺失。"
        ok_left = _button_rects()[0].left
        text = render_fit(msg, 32, TEXT, ok_left - PANEL_RECT.left - 60, max_lines=2, max_h=84, align="left")
        surf.blit(text, text.get_rect(midleft=(PANEL_RECT.left + 30, footer_y)))
        for key, rect, label in zip(("ok", "cancel"), _button_rects(), ("確定", "取消")):
            hover = _hover == key
            pygame.draw.rect(surf, HOVER_FILL if hover else DONE_FILL, rect, border_radius=12)
            pygame.draw.rect(surf, ACCENT if hover else BORDER, rect, 3, border_radius=12)
            t = render_fit(label, 32, ACCENT if hover else TEXT, rect.width - 16, max_lines=1)
            surf.blit(t, t.get_rect(center=rect.center))
    else:
        hint = render_fit("點選已過完的章節或結局可以跳過去；？？？是還沒過完的部分", 32, DIM,
                          PANEL_RECT.width - 60, max_lines=2, max_h=84, align="left")
        surf.blit(hint, hint.get_rect(midleft=(PANEL_RECT.left + 30, footer_y)))


def draw_overlay(screen, scale, offset):
    """在實際視窗上（縮放後的畫面之上）畫劇情進度 UI。"""
    area = ICON_RECT.union(PANEL_RECT) if _open else ICON_RECT
    layer = pygame.Surface((area.right + 4, area.bottom + 4), pygame.SRCALPHA)
    _draw_icon(layer)
    if _open:
        _draw_panel(layer)
    if scale != 1:
        layer = pygame.transform.smoothscale(
            layer, (max(1, int(layer.get_width() * scale)), max(1, int(layer.get_height() * scale))))
    screen.blit(layer, offset)
