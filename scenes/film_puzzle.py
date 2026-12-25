"""褐色底片拼圖：把 negative.png 切成 4x4，全部打亂排滿方框，交換任意兩塊直到拼回原圖。

碎片收集（state，存進 save.json 的 "film"）：
    主要那疊（16 塊裡的 12 塊）在劉炯朗館 → 湖畔碼頭的必經路上自動撿到；
    其餘 4 塊散落在大地圖上：撿到那疊時從 SPOT_POOL 隨機抽 4 個位置（存進 state["spots"]），靠近後按 E 或點它撿起
    湊齊 16 塊才能拼；拼到一半可以關掉，下次打開維持原樣
    run_film_view()：大地圖、釣魚畫面的「底片」按鈕 → 沒湊齊時看已撿到的碎片；湊齊 → 拼圖；拼好 → 看完成的底片

操作：
    點第一塊 → 桃紅色外框；再點第二塊 → 互換；點同一塊兩次 → 取消選取
    也可以把一塊拖到另一塊上面互換（觸控會被 SDL 轉成滑鼠事件，一樣能用）
畫面：
    放大用最近鄰縮放（像素不模糊）；碎片之間有深色接縫，相鄰兩塊接對時中間的接縫消失
    開始時沒有任何一塊在正確位置；完成後碎片不能再動，圖片維持褐色底片

用法：
    from scenes.film_puzzle import run_film_puzzle
    run_film_puzzle()      # 拼好、玩家點一下後返回
"""
import random
import sys

import pygame

from scenes import sfx
from scenes.dialogue_scene import (
    ASSET_DIR, FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present,
    get_virtual_screen, handle_window_event, screen_to_virtual,
)

# ---------------- 可調整設定 ----------------
IMAGE = "negative.png"                 # assets/obj/negative.png（140x140 像素圖）
N = 4                                  # 4x4 = 16 塊
BOARD_PX = 700                         # 方框邊長（140 x 5 倍）
BOARD = pygame.Rect(0, 0, BOARD_PX, BOARD_PX)
BOARD.midtop = (SCREEN_W // 2, 150)
CELL = BOARD_PX // N

START_TEXT = "碎片都湊齊了。但這些圖片是什麼"
DONE_TEXT = "底片拼好了。這棟是……？"
CONTINUE_TEXT = "點一下繼續 ▶"
HOW_TO_TEXT = "點兩塊碎片交換位置，也可以直接拖曳。"   # 操作說明：第一次交換之前才顯示
# 底片旁邊的說明（看底片、拼圖時顯示在方框右邊）：拼好之前字是斷的（NOTE_BROKEN_TEXT），拼好才完整；
# 第二句只在還沒湊齊時顯示，{n} 是還缺幾片
NOTE_BROKEN_TEXT = "背面畫著熟悉的顏文字 (･◡･)/，旁邊寫著：「材料……好，就來……吧。」"
NOTE_TEXT = "背面畫著熟悉的顏文字 (･◡･)/，旁邊寫著：「材料準備好，就來這裡吧。」"
NOTE_MISSING_TEXT = "只是底片還缺了{n}片，散落在校園裡。"
NOTE_RECT = pygame.Rect(BOARD.right + 60, BOARD.top + 40, SCREEN_W - BOARD.right - 60 - 50, 0)   # 高度依文字
DONE_WAIT_MS = 600                     # 完成後多久才能點擊繼續（避免連點直接跳過）

# 顏色（跟 film_puzzle.html 一樣）
INK = (70, 40, 42)                     # 深色：接縫、外框、文字
PAPER = (246, 238, 221)                # 文字框底色
TAN = (199, 154, 104)                  # 外框中間那圈
WOOD, WOOD_LINE = (138, 88, 69), (123, 76, 60)
SEAM = INK
SEAM_W = 4                             # 沒接對的兩塊之間的接縫寬度
PINK = (224, 33, 138)                  # 選取外框（桃紅色）
OVER = (251, 220, 146)                 # 拖曳時，放下去會互換的那塊
TEXT = INK
HINT = INK
DRAG_THRESHOLD = 8                     # 按住移動超過幾像素才算拖曳

# 散落在大地圖上的 4 塊碎片編號（0~15）；其餘 12 塊是路上撿到的那一疊
LOOSE_TILES = [2, 7, 9, 14]
MAIN_TILES = [t for t in range(N * N) if t not in LOOSE_TILES]
# 散落碎片的候選位置（地圖座標，都在路上、走得到、離化學館遠一點）；每輪隨機抽 len(LOOSE_TILES) 個
SPOT_POOL = [
    (153, 263), (874, 282), (466, 706), (514, 338), (258, 698), (194, 434),
    (306, 186), (418, 466), (274, 314), (410, 282), (626, 330), (362, 682),
]
CLOSE_RECT = pygame.Rect(SCREEN_W - 120, 24, 96, 72)   # 拼圖、檢視畫面右上角的「關閉」
# --------------------------------------------

# ---------------- 收集狀態 ----------------
# spots：[[x, y, 碎片編號], ...]，散落碎片這一輪的位置；found：撿到的是 spots 的第幾個
state = {"main": False, "spots": [], "found": [], "solved": False, "board": None, "swapped": False}
on_change = None                       # 狀態改變時呼叫（main.py 用來存檔）


def reset():
    state.update(main=False, spots=[], found=[], solved=False, board=None, swapped=False)


def load(data):
    """從存檔還原；data 是 dump() 的結果（None = 全新）。"""
    reset()
    if not isinstance(data, dict):
        return
    state["main"] = bool(data.get("main"))
    spots = data.get("spots") or []
    if (isinstance(spots, list) and len(spots) == len(LOOSE_TILES)
            and all(isinstance(p, list) and len(p) == 3 for p in spots)):
        state["spots"] = [list(p) for p in spots]
    elif state["main"]:
        _pick_spots()
    if data.get("found") == "all":                       # 測試／跳轉用：全部撿到
        state["found"] = list(range(len(LOOSE_TILES)))
    else:
        state["found"] = [f for f in data.get("found") or [] if isinstance(f, int) and 0 <= f < len(LOOSE_TILES)]
    state["solved"] = bool(data.get("solved"))
    if state["solved"]:                                  # 拼好了就一定 16 塊都有（跳到化學館時只給 solved）
        state["main"] = True
        if not state["spots"]:
            _pick_spots()
        state["found"] = list(range(len(LOOSE_TILES)))
    state["swapped"] = bool(data.get("swapped"))
    b = data.get("board")
    if isinstance(b, list) and sorted(b) == list(range(N * N)):
        state["board"] = list(b)


def dump():
    return {k: ([list(x) if isinstance(x, list) else x for x in v] if isinstance(v, list) else v)
            for k, v in state.items()}


def _pick_spots():
    """隨機決定這一輪散落碎片的位置。"""
    picks = random.sample(SPOT_POOL, len(LOOSE_TILES))
    state["spots"] = [[x, y, t] for (x, y), t in zip(picks, LOOSE_TILES)]


def _changed():
    if on_change:
        on_change()


def owned_tiles():
    tiles = list(MAIN_TILES) if state["main"] else []
    return tiles + [state["spots"][f][2] for f in state["found"] if f < len(state["spots"])]


def count():
    return len(owned_tiles())


def complete():
    return count() == N * N


def collect_main():
    state["main"] = True
    if not state["spots"]:
        _pick_spots()
    _changed()


def collect(index):
    """撿到第 index 個散落碎片（state["spots"] 的索引）。"""
    if index not in state["found"]:
        state["found"].append(index)
        _changed()


def tile_image(tile, size):
    """第 tile 塊碎片的小圖（給大地圖上的閃光碎片、按鈕圖示用）。"""
    img = _load_image()
    sub = img.subsurface(pygame.Rect((tile % N) * CELL, (tile // N) * CELL, CELL, CELL))
    return pygame.transform.scale(sub, (size, size))


def draw_film_button(target, rect, hover, font):
    """「底片」按鈕：深色圓角框裡一小張底片，框的左邊寫「底片 n/16」。"""
    box = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(box, (70, 50, 20, 240) if hover else (10, 10, 25, 200), box.get_rect(), border_radius=16)
    pygame.draw.rect(box, (255, 230, 150) if hover else (180, 180, 255), box.get_rect(), 3, border_radius=16)
    target.blit(box, rect)
    icon = pygame.transform.scale(_load_image(), (rect.width - 28, rect.height - 28))
    target.blit(icon, icon.get_rect(center=(rect.centerx, rect.centery - (3 if hover else 0))))
    label = "底片" if state["solved"] else f"底片 {count()}/{N * N}"
    from scenes.campus_map import _outlined
    surf = _outlined(font, label, (255, 230, 150) if hover else (255, 255, 255), 2)
    target.blit(surf, surf.get_rect(midright=(rect.left - 12, rect.centery)))


def _quit():
    pygame.quit()
    sys.exit()


def _placeholder():
    """還沒有 negative.png 時用的褐色像素佔位圖（一棟建築）。"""
    s = pygame.Surface((140, 140))
    for y in range(140):
        c = 70 + y // 4
        pygame.draw.line(s, (c + 30, c + 10, c - 20), (0, y), (139, y))
    pygame.draw.rect(s, (60, 38, 20), (0, 112, 140, 28))
    pygame.draw.rect(s, (150, 112, 70), (22, 40, 96, 72))
    pygame.draw.polygon(s, (110, 76, 44), [(16, 42), (70, 14), (124, 42)])
    for row in range(3):
        for col in range(5):
            pygame.draw.rect(s, (70, 46, 26), (30 + col * 17, 50 + row * 18, 9, 11))
    pygame.draw.rect(s, (54, 34, 18), (62, 92, 16, 20))
    return s


_image_cache = []


def _load_image():
    if _image_cache:
        return _image_cache[0]
    try:
        img = pygame.image.load(str(ASSET_DIR / "obj" / IMAGE)).convert_alpha()
    except (FileNotFoundError, pygame.error):
        print(f"[film_puzzle] 找不到圖片：{ASSET_DIR / 'obj' / IMAGE}（使用佔位圖）")
        img = _placeholder()
    img = pygame.transform.scale(img, (BOARD_PX, BOARD_PX))       # 最近鄰放大，不模糊
    _image_cache.append(img)
    return img


def _derangement(n, rnd=random):
    """打亂 0..n-1，且沒有任何一個留在原位。"""
    order = list(range(n))
    while True:
        rnd.shuffle(order)
        if all(order[i] != i for i in range(n)):
            return order


def joined_right(board, pos):
    """pos 和右邊那格的碎片是否接對（原圖中也是左右相鄰）。"""
    a, b = board[pos], board[pos + 1]
    return a % N != N - 1 and b == a + 1


def joined_down(board, pos):
    a, b = board[pos], board[pos + N]
    return b == a + N


def _cell_rect(pos):
    return pygame.Rect(BOARD.x + (pos % N) * CELL, BOARD.y + (pos // N) * CELL, CELL, CELL)


def _pos_at(p):
    if not BOARD.collidepoint(p):
        return None
    return ((p[1] - BOARD.y) // CELL) * N + (p[0] - BOARD.x) // CELL


_ZH_NUM = "零一兩三四五六七八九十"


_NO_LINE_START = "，。、？！：；」』）…"


def _wrap_cjk(text, font, max_w):
    """逐字換行，標點不放行首（往上一行塞）。"""
    from scenes.dialogue_scene import _wrap
    lines = _wrap(text, font, max_w)
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in _NO_LINE_START:
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:]
    return [ln for ln in lines if ln]


def _draw_note(canvas, font, show_missing=True):
    """方框右邊的說明：米色紙框＋深色雙框，文字自動換行。show_missing：還沒湊齊時加上第二句。"""
    missing = N * N - count() if show_missing else 0
    paras = [NOTE_TEXT if state["solved"] else NOTE_BROKEN_TEXT] + ([NOTE_MISSING_TEXT.format(n=_ZH_NUM[missing] if missing <= 10 else missing)]
                           if missing else [])
    lines = []
    for i, p in enumerate(paras):
        if i:
            lines.append("")
        lines += _wrap_cjk(p, font, NOTE_RECT.width - 48)
    h = sum(font.get_linesize() + 6 if ln else 14 for ln in lines) + 40
    r = pygame.Rect(NOTE_RECT.x, NOTE_RECT.y, NOTE_RECT.width, h)
    pygame.draw.rect(canvas, INK, r.inflate(12, 12))
    pygame.draw.rect(canvas, TAN, r.inflate(6, 6))
    pygame.draw.rect(canvas, INK, r)
    pygame.draw.rect(canvas, PAPER, r.inflate(-6, -6))
    y = r.y + 20
    for ln in lines:
        if ln:
            canvas.blit(font.render(ln, FONT_ANTIALIAS, TEXT), (r.x + 24, y))
            y += font.get_linesize() + 6
        else:
            y += 14


def _box(canvas, font, text, center):
    """米色紙框＋深色雙框（同 HTML 的 .box），文字置中。"""
    t = font.render(text, FONT_ANTIALIAS, TEXT)
    r = t.get_rect(center=center).inflate(44, 22)
    pygame.draw.rect(canvas, INK, r.inflate(12, 12))
    pygame.draw.rect(canvas, TAN, r.inflate(6, 6))
    pygame.draw.rect(canvas, INK, r)
    pygame.draw.rect(canvas, PAPER, r.inflate(-6, -6))
    canvas.blit(t, t.get_rect(center=r.center))


def _backdrop():
    bg = pygame.Surface((SCREEN_W, SCREEN_H))               # 木紋背景
    bg.fill(WOOD)
    for y in range(0, SCREEN_H, 96):
        pygame.draw.rect(bg, WOOD_LINE, (0, y, SCREEN_W, 4))
    return bg


def _pieces():
    img = _load_image()
    return [img.subsurface(_cell_rect(i).move(-BOARD.x, -BOARD.y)).copy() for i in range(N * N)]


def _draw_frame(canvas):
    pygame.draw.rect(canvas, INK, BOARD.inflate(40, 40))          # 外框：深色－褐色－深色
    pygame.draw.rect(canvas, TAN, BOARD.inflate(32, 32))
    pygame.draw.rect(canvas, INK, BOARD.inflate(16, 16))


def _draw_close(canvas, font, hover):
    pygame.draw.rect(canvas, INK, CLOSE_RECT)
    pygame.draw.rect(canvas, OVER if hover else PAPER, CLOSE_RECT.inflate(-8, -8))
    t = font.render("關閉", FONT_ANTIALIAS, INK)
    canvas.blit(t, t.get_rect(center=CLOSE_RECT.center))


def _is_close(event):
    if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
        return True
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        pos = screen_to_virtual(event.pos)
        return pos is not None and CLOSE_RECT.collidepoint(pos)
    return False


def show_acquired():
    """第一次撿到那疊底片：在目前畫面（變暗）正中央顯示撿到的底片，點一下／空白鍵／Enter 關閉。"""
    run_film_view(acquired=True)


def run_film_view(acquired=False):
    """「底片」按鈕：湊齊且沒拼好 → 拼圖；否則顯示目前的底片（沒撿到的格子空著）。
    acquired：剛撿到時的展示（背景是目前畫面變暗，沒有「關閉」鈕）。回傳 True = 這次剛好拼好。"""
    if complete() and not state["solved"] and not acquired:
        return run_film_puzzle() is not None
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    small = _make_font(32)
    if acquired:
        from scenes.dialogue_scene import get_virtual_snapshot
        backdrop = get_virtual_snapshot()
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        backdrop.blit(shade, (0, 0))
        sfx.play("catch")
    else:
        backdrop = _backdrop()
    pieces = _pieces()
    owned = owned_tiles()
    if state["solved"]:
        layout = list(range(N * N))
    else:                                   # 撿到的碎片亂放在格子裡，沒撿到的格子空著
        rnd = random.Random(7)
        slots = _derangement(N * N, rnd)
        layout = [t if t in owned else None for t in slots]
    mouse = (0, 0)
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
            elif _is_close(event) or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1) or (
                    event.type == pygame.KEYDOWN and event.key in (pygame.K_SPACE, pygame.K_RETURN)):
                sfx.play("paper")
                return False
        canvas.blit(backdrop, (0, 0))
        _draw_frame(canvas)
        for pos, tile in enumerate(layout):
            r = _cell_rect(pos)
            if tile is None:
                pygame.draw.rect(canvas, SEAM, r)
            else:
                canvas.blit(pieces[tile], r)
        if not state["solved"]:
            for pos in range(N * N):
                r = _cell_rect(pos)
                if pos % N != N - 1:
                    pygame.draw.line(canvas, SEAM, (r.right, r.top), (r.right, r.bottom - 1), SEAM_W)
                if pos < N * (N - 1):
                    pygame.draw.line(canvas, SEAM, (r.left, r.bottom), (r.right - 1, r.bottom), SEAM_W)
        _box(canvas, small, "底片" if state["solved"] else f"底片 {len(owned)}/{N * N}", (SCREEN_W // 2, 70))
        _draw_note(canvas, small)
        if acquired:
            _box(canvas, small, CONTINUE_TEXT, (SCREEN_W - 200, SCREEN_H - 60))
        else:
            _draw_close(canvas, small, CLOSE_RECT.collidepoint(mouse))
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


def run_film_puzzle():
    """拼圖。拼好、玩家點一下後回傳交換次數（並記為 solved）；按「關閉」／Esc 回傳 None（盤面保留）。"""
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    font = _make_font(44)
    small = _make_font(32)
    backdrop = _backdrop()
    pieces = _pieces()
    if state["board"] is None:
        state["board"] = _derangement(N * N)
    board = state["board"]                 # board[格子] = 碎片編號（和 state 共用，關掉再開維持原樣）
    swaps = 0
    selected = None
    press = None                           # (格子, 按下位置)
    dragging = False
    mouse = (0, 0)
    done_at = None

    def solved():
        return all(board[i] == i for i in range(N * N))

    def swap(a, b):
        nonlocal swaps, done_at
        board[a], board[b] = board[b], board[a]
        swaps += 1
        state["swapped"] = True                    # 換過一次就不再顯示操作說明
        sfx.play("pickup")
        if solved():
            done_at = pygame.time.get_ticks()
            state["solved"] = True
            sfx.play("catch")
        _changed()

    pygame.key.stop_text_input()
    pygame.event.clear()
    while True:
        clock.tick(60)
        now = pygame.time.get_ticks()
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _quit()
            elif handle_window_event(event):
                continue
            if done_at is not None:                        # 完成：不能再動，點一下（或 Enter）繼續
                if now - done_at >= DONE_WAIT_MS and (
                        (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1)
                        or (event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_SPACE))):
                    sfx.play("paper")
                    return swaps
                continue
            if _is_close(event):                           # 拼到一半先收起來
                sfx.play("paper")
                return None
            if event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True)
                if press and not dragging and (abs(mouse[0] - press[1][0]) + abs(mouse[1] - press[1][1])) > DRAG_THRESHOLD:
                    dragging = True
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = screen_to_virtual(event.pos)
                if pos is None:
                    continue
                mouse = pos
                cell = _pos_at(pos)
                press = (cell, pos) if cell is not None else None
                dragging = False
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if press is None:
                    continue
                pos = screen_to_virtual(event.pos, clamp=True)
                src, target = press[0], _pos_at(pos)
                if dragging:                               # 拖到另一塊上 → 互換
                    if target is not None and target != src:
                        swap(src, target)
                    selected = None
                else:                                      # 點擊
                    if target == src:
                        if selected is None:
                            selected = src
                        elif selected == src:
                            selected = None                # 點同一塊兩次 → 取消
                        else:
                            swap(selected, src)
                            selected = None
                press, dragging = None, False

        # ---- 畫面 ----
        canvas.blit(backdrop, (0, 0))
        _draw_frame(canvas)
        drag_src = press[0] if (press and dragging) else None
        for pos in range(N * N):
            r = _cell_rect(pos)
            if pos == drag_src:
                pygame.draw.rect(canvas, SEAM, r)          # 被拖起來的那格先空著
            else:
                canvas.blit(pieces[board[pos]], r)
        for pos in range(N * N):                           # 接縫：接對的就不畫
            r = _cell_rect(pos)
            if pos % N != N - 1 and not (joined_right(board, pos) and drag_src not in (pos, pos + 1)):
                pygame.draw.line(canvas, SEAM, (r.right, r.top), (r.right, r.bottom - 1), SEAM_W)
            if pos < N * (N - 1) and not (joined_down(board, pos) and drag_src not in (pos, pos + N)):
                pygame.draw.line(canvas, SEAM, (r.left, r.bottom), (r.right - 1, r.bottom), SEAM_W)
        if selected is not None and done_at is None:
            pygame.draw.rect(canvas, PINK, _cell_rect(selected).inflate(-2, -2), 6)
        if drag_src is not None:                           # 拖曳中的碎片跟著游標
            target = _pos_at(mouse)
            if target is not None and target != drag_src:
                pygame.draw.rect(canvas, OVER, _cell_rect(target), 6)
            pr = pieces[board[drag_src]].get_rect(center=mouse)
            shadow = pygame.Surface(pr.size, pygame.SRCALPHA)
            shadow.fill((40, 20, 22, 100))
            canvas.blit(shadow, pr.move(0, 14))
            held = pieces[board[drag_src]].copy()
            held.set_alpha(235)
            canvas.blit(held, pr)

        _box(canvas, small, f"交換 {swaps} 次", (SCREEN_W // 2, 70))
        _draw_note(canvas, small, show_missing=False)
        msg = DONE_TEXT if done_at is not None else START_TEXT
        _box(canvas, font, msg, (SCREEN_W // 2, BOARD.bottom + 90))
        if not state["swapped"]:
            _box(canvas, small, HOW_TO_TEXT, (SCREEN_W // 2, BOARD.bottom + 170))
        if done_at is not None and now - done_at >= DONE_WAIT_MS:
            _box(canvas, small, CONTINUE_TEXT, (SCREEN_W - 200, SCREEN_H - 60))
        elif done_at is None:
            _draw_close(canvas, small, CLOSE_RECT.collidepoint(mouse))

        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


if __name__ == "__main__":
    from scenes.dialogue_scene import init_display
    init_display("Film Puzzle Test")
    run_film_puzzle()
    pygame.quit()