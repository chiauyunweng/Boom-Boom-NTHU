"""釣魚小遊戲（放在 scenes/fishing_scene.py）。

用法：
    from scenes.dialogue_scene import play_dialogue
    from scenes.fishing_scene import play_fishing

    play_dialogue("fishing_intro")
    inventory = play_fishing()          # 湊齊化學館華容道要的物品後再釣起一次（離散數學老師）就結束，或按「大地圖」（ESC）返回
    inventory = play_fishing(owned=["DYY的銅板", "DYY的銅板"])   # 從化學館回來補釣：帶著已經有的物品
    if fishing_scene.last_fished_out:   # 湊齊後又釣了一次 → 離散數學老師
        play_dialogue("fishing_quit")

流程：
    第一階段：SPACE 啟動判定線 → 再按 SPACE 停止 → 播放收線動畫 → 判定
    第二階段：成功 → 顯示物品（按 SPACE 回到第一階段）；失敗 → 顯示「沒釣到東西。」2 秒後自動回到第一階段
    物品可以重複釣到。要釣什麼、各幾個由這一輪化學館的華容道決定（alchemy_scene.required_items()），
    畫面上不寫出需要什麼；還缺的物品比較容易上鉤（NEED_WEIGHT）。
    還沒有氫化鋁鋰時，這次釣魚的前 3 次釣起之中一定有一次是它（GUARANTEED_ITEM / GUARANTEED_WITHIN）。
    清單全部湊齊時先正常拿到最後一個物品（all_items_collected = True）；湊齊之後「下一次」釣起來的
    就是離散數學老師 → 直接結束（last_fished_out = True，接 fishing_quit）。進來時就已經湊齊也一樣：下一次釣起就是老師。
    任何時候（收線動畫中除外）都可以按右上角「大地圖」或 ESC 離開，已釣到的物品會帶走。

素材（缺少時會印出警告；判定條三件缺少時用簡易方塊代替，方便先測試）：
    assets/ui/ui_game_judge_bar.png, ui_game_judge_range.png, ui_game_judge_line.png
    assets/bg/bg_game_sky.png, bg_game_move_cloud.png, bg_game_move_water.png, bg_game_dock.png
    assets/bg/bg_rod_1~5.png（收線）, bg_sparkles_1~4.png（循環）
    物品圖 obj_*.png：依序嘗試 assets/obj、assets/ui、assets/bg、assets/char、assets
物品說明文字：dialogues/dialogue_fishing_item_texts.json 的 "items"（物品名稱 → 說明）
"""
import json
import random
import sys

import pygame

from scenes import settings, sfx
from scenes.dialogue_scene import (
    ASSET_DIR, FONT_ANTIALIAS, SCREEN_H, SCREEN_W, SPEAKER_COLOR, TEXT_COLOR,
    _make_font, _present, _resolve_dialogue, _wrap,
    get_virtual_screen, handle_window_event, init_display, screen_to_virtual,
)

# ---------------- 可調整設定 ----------------
BAR_POS = (1650, 150)          # 判定條左上角
LINE_SPEED = 700               # 判定線速度（px/秒）
CLOUD_SPEED = 30               # 雲向左捲動速度（px/秒）
WATER_SPEED = 90               # 水向左捲動速度（px/秒）
ROD_FPS = 8                    # 釣竿收線動畫每秒幾幀
SPARKLE_FPS = 6                # sparkles 每秒幾幀
ROD_FRAMES = 5
SPARKLE_FRAMES = 4

FAIL_TEXT = "沒釣到東西。"
FAIL_DISPLAY_MS = 2000         # 超過這個時間沒按 SPACE 就自動回到釣魚畫面
FAIL_SKIP_GUARD_MS = 200       # 失敗畫面剛出現的這段時間內按 SPACE 不算（避免收線時連按直接跳過）
FAIL_TEXT_SIZE = 96            # 比對話文字（32）大；Unifont 請用 16 的倍數
OUTLINE_PX = 4                 # 黑框粗細
ITEM_NAME_SIZE = 64
ITEM_DESC_SIZE = 32
ITEM_NAME_Y = 780              # 物品名稱（上緣）的 y；說明文字接在名稱下方
ITEM_DESC_MAX_W = 1300
HINT_TEXT = "按 SPACE 繼續"
SEAM_OVERLAP = 2               # 水面捲動：相鄰兩張圖重疊的像素數（消除接縫細線）

INSTRUCTION_TITLE = "釣魚操作說明"
INSTRUCTION_LINES = [
    "1. 按 SPACE，判定線開始上下移動",
    "2. 再按 SPACE，判定線停止並收線",
    "3. 判定線停在判定範圍內，就能釣到東西",
    "4. 釣到物品後，按 SPACE 繼續",
    "5. 沒釣到時會自動重來，也可以按 SPACE 立即重來",
]
INSTRUCTION_START = "按 SPACE 開始"
TITLE_SIZE = 64
HINT_READY = "按 SPACE 開始移動判定線"
HINT_MOVING = "按 SPACE 停止判定線"
OVERLAY_ALPHA = 170            # 物品畫面的半透明黑底（0~255）

NEED_WEIGHT = 4               # 還沒湊夠數量的物品上鉤機率是其他物品的幾倍
GUARANTEED_ITEM = "氫化鋁鋰"   # 華容道的目標方塊：還沒有的話，這次釣魚的前 GUARANTEED_WITHIN 次一定會釣到
GUARANTEED_WITHIN = 3

# 右上角紅色圖釘按鈕：離開成功湖、打開校園大地圖（左上角是音量等按鈕）
from scenes.campus_map import draw_map_button, map_button_rect
LEAVE_RECT = map_button_rect("topright")
FILM_RECT = map_button_rect("bottomright")    # 右下角：底片（撿到碎片之後才出現）
LEAVE_KEYS = (pygame.K_ESCAPE,)

AUTO_START_AFTER_RETURN = False   # True：回到釣魚畫面且收線動畫結束後，判定線自動開始動

# (內部 id, 圖檔名, 物品名稱)
ITEMS = [
    ("bicycle", "obj_bicycle", "高姐姐的腳踏車"),
    ("garbage", "obj_garbage", "學生腐爛的夢想"),
    ("coin", "obj_coin", "DYY的銅板"),
    ("fisherman_bag", "obj_fisherman_bag", "漁父的包包"),
    ("Li", "obj_Li", "氫化鋁鋰"),
    ("love_letter", "obj_love_letter", "卡比獸的情書"),
]
# --------------------------------------------

INTRO, READY, MOVING, REELING, ITEM, FAIL, RETURN = (
    "intro", "ready", "moving", "reeling", "item", "fail", "return")
PHASE1_STATES = (INTRO, READY, MOVING, REELING, RETURN)   # sparkles 只在這些狀態播放


def _load(name):
    prefix = name.split("_", 1)[0]
    for folder in (prefix, "obj", "ui", "bg", "char", ""):
        path = ASSET_DIR / folder / f"{name}.png"
        if path.exists():
            return pygame.image.load(str(path)).convert_alpha()
    print(f"[fishing_scene] 找不到素材：{name}.png（已搜尋 {ASSET_DIR} 底下的 {prefix}/obj/ui/bg/char）")
    return None


def _placeholder(size, color, radius=0):
    s = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.rect(s, color, s.get_rect(), border_radius=radius)
    return s


def _arc_height(bar):
    """判定條上下端圓弧的高度：由上往下找第一列幾乎填滿整個寬度的位置。"""
    w, h = bar.get_size()
    for y in range(h // 2):
        if bar.subsurface((0, y, w, 1)).get_bounding_rect(min_alpha=1).width >= w * 0.9:
            return y
    return 0


def _outlined(font, text, color, px=OUTLINE_PX):
    base = font.render(text, FONT_ANTIALIAS, color)
    edge = font.render(text, FONT_ANTIALIAS, (0, 0, 0))
    surf = pygame.Surface((base.get_width() + 2 * px, base.get_height() + 2 * px), pygame.SRCALPHA)
    for dx in range(-px, px + 1):
        for dy in range(-px, px + 1):
            if dx * dx + dy * dy <= px * px:
                surf.blit(edge, (px + dx, px + dy))
    surf.blit(base, (px, px))
    return surf


def _blit_scroll(target, img, y, offset, overlap=0):
    """向左捲動並無縫重複。overlap：相鄰兩張重疊的像素，用來蓋掉接縫的細線。"""
    step = img.get_width() - overlap
    x = -(int(offset) % step)       # offset 增加 → 畫面向左捲動
    while x < SCREEN_W:
        target.blit(img, (x, y))
        x += step


def _fit_to_screen(img):
    """物品圖當成整張畫面的素材：剛好 1920x1080 就直接貼 (0,0)；
    尺寸不同（例如比畫面大）就等比縮放到完整放進 1920x1080 內並置中，不會超出畫面。"""
    if img is None:
        return None, (0, 0)
    w, h = img.get_size()
    if (w, h) == (SCREEN_W, SCREEN_H):
        return img, (0, 0)
    scale = min(SCREEN_W / w, SCREEN_H / h)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    print(f"[fishing_scene] 物品圖尺寸是 {w}x{h}，已縮放到 {size[0]}x{size[1]} 置中顯示")
    return pygame.transform.smoothscale(img, size), ((SCREEN_W - size[0]) // 2, (SCREEN_H - size[1]) // 2)


def _load_descriptions():
    try:
        with open(_resolve_dialogue("fishing_item_texts"), "r", encoding="utf-8") as f:
            return json.load(f).get("items", {})
    except (FileNotFoundError, ValueError):
        print("[fishing_scene] 讀不到 fishing_item_texts.json，物品說明將是空白")
        return {}


class FishingGame:
    def __init__(self, show_instructions=True, owned=None, needed=None):
        # --- 素材 ---
        self.bg_sky = _load("bg_game_sky")
        self.bg_cloud = _load("bg_game_move_cloud")
        self.bg_water = _load("bg_game_move_water")
        self.bg_dock = _load("bg_game_dock")
        self.rod = [_load(f"bg_rod_{i}") for i in range(1, ROD_FRAMES + 1)]
        self.sparkles = [_load(f"bg_sparkles_{i}") for i in range(1, SPARKLE_FRAMES + 1)]

        self.bar = _load("ui_game_judge_bar") or _placeholder((80, 780), (60, 60, 60, 255), 40)
        self.range_img = _load("ui_game_judge_range") or _placeholder((80, 200), (80, 220, 120, 150))
        self.line_img = _load("ui_game_judge_line") or _placeholder((160, 12), (255, 60, 60, 255))

        self.bar_rect = self.bar.get_rect(topleft=BAR_POS)
        self.arc = _arc_height(self.bar)
        self.line_x = self.bar_rect.centerx - self.line_img.get_width() // 2   # 線中心與判定條中心共用 x
        self.line_h = self.line_img.get_height()
        scale = settings.diff("fishing_range_scale")          # 難度：settings.DIFFICULTY
        if scale != 1:
            self.range_img = pygame.transform.smoothscale(
                self.range_img, (self.range_img.get_width(), max(8, int(self.range_img.get_height() * scale))))
        self.line_speed = settings.diff("fishing_line_speed")   # LINE_SPEED 是 normal 的值
        self.range_h = self.range_img.get_height()

        # --- 物品 ---
        descriptions = _load_descriptions()
        all_items = [{"id": i, "image": _load(img), "name": n, "description": descriptions.get(n, "")}
                     for i, img, n in ITEMS]
        by_name = {it["name"]: it for it in all_items}
        self.items = all_items                                                 # 每次都從全部物品裡釣（可以重複）
        self.inventory = [{"id": by_name[n]["id"], "name": n, "description": by_name[n]["description"]}
                          for n in (owned or []) if n in by_name]               # 之前已經釣到的（可重複）
        self.needed = dict(needed or {})                                       # {物品名稱: 需要幾個}
        self.all_items_collected = self.complete()          # True：下一次釣起來的就是離散數學老師
        self.catches = 0                                    # 這次釣魚成功釣起幾次
        # 前 GUARANTEED_WITHIN 次裡隨機挑一次一定是氫化鋁鋰（已經有了就不保證）
        self.guaranteed_at = (None if self.count(GUARANTEED_ITEM) or GUARANTEED_ITEM not in by_name
                              else random.randrange(GUARANTEED_WITHIN))
        self.current = None

        # --- 文字 ---
        self.fail_surf = _outlined(_make_font(FAIL_TEXT_SIZE), FAIL_TEXT, TEXT_COLOR)
        self.name_font = _make_font(ITEM_NAME_SIZE)
        self.desc_font = _make_font(ITEM_DESC_SIZE)
        self.hint_surf = _outlined(self.desc_font, HINT_TEXT, TEXT_COLOR, 2)
        self.hint_ready = _outlined(self.desc_font, HINT_READY, TEXT_COLOR, 2)
        self.hint_moving = _outlined(self.desc_font, HINT_MOVING, TEXT_COLOR, 2)
        title_font = _make_font(TITLE_SIZE)
        self.intro_surfs = [_outlined(title_font, INSTRUCTION_TITLE, SPEAKER_COLOR)]
        self.intro_surfs += [_outlined(self.desc_font, t, TEXT_COLOR, 2) for t in INSTRUCTION_LINES]
        self.intro_start = _outlined(self.name_font, INSTRUCTION_START, SPEAKER_COLOR)
        self.overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        self.overlay.fill((0, 0, 0, OVERLAY_ALPHA))
        self.item_image = None
        self.item_pos = (0, 0)
        self.item_surfs = []          # 名稱與說明 [(surface, (x, y)), ...]，最後才畫（最上層）

        # --- 狀態 ---
        self.t = 0.0                  # 背景捲動用
        self.sparkle_t = 0.0
        self.rod_t = 0.0
        self.fail_timer = 0
        self.done = False
        self.fished_out = False       # True：這次剛好湊齊華容道要的物品（→ 接離散數學老師 fishing_quit）
        self._reset_phase1()
        self.state = INTRO if show_instructions else READY

    # ---------- 第一階段 ----------
    # ---------- 要釣的物品 ----------
    def count(self, name):
        return sum(it["name"] == name for it in self.inventory)

    def complete(self):
        return bool(self.needed) and all(self.count(n) >= k for n, k in self.needed.items())

    def _weight(self, item):
        return NEED_WEIGHT if self.count(item["name"]) < self.needed.get(item["name"], 0) else 1

    def _reset_phase1(self):
        lo = self.bar_rect.top + self.arc
        hi = self.bar_rect.bottom - self.arc - self.range_h
        self.range_y = random.randint(lo, hi) if hi >= lo else self.bar_rect.centery - self.range_h // 2
        self.line_y = float(self.bar_rect.bottom - self.line_h)   # 起始在判定條最底部
        self.direction = -1                                       # 先往上
        self.state = READY

    def _move_line(self, dt):
        self.line_y += self.direction * self.line_speed * dt
        top, bottom = self.bar_rect.top, self.bar_rect.bottom - self.line_h
        if self.line_y <= top:
            self.line_y, self.direction = top, 1
        elif self.line_y >= bottom:
            self.line_y, self.direction = bottom, -1

    def _judge(self):
        center_y = self.line_y + self.line_h / 2
        if self.range_y <= center_y <= self.range_y + self.range_h:
            self.on_success()
        else:
            self.on_fail()

    # ---------- 第二階段 ----------
    def on_success(self):
        if self.all_items_collected:  # 材料湊齊之後再釣起來的：離散數學老師（直接結束，接 fishing_quit）
            sfx.stop_fisherman_sound()
            self.fished_out = True
            self.done = True
            return
        if self.catches == self.guaranteed_at and not self.count(GUARANTEED_ITEM):
            item = next(it for it in self.items if it["name"] == GUARANTEED_ITEM)
        else:
            item = random.choices(self.items, weights=[self._weight(it) for it in self.items])[0]
        self.catches += 1
        self.inventory.append({"id": item["id"], "name": item["name"], "description": item["description"]})
        self.all_items_collected = self.complete()
        self.current = item
        self._build_item_surfs(item)
        self.state = ITEM
        sfx.play("catch")
        if item["id"] == "fisherman_bag" or item["name"] in ("漁父的包包", "漁夫的包包"):
            sfx.play_fisherman_sound(3, f"釣魚關卡釣起「{item['name']}」")

    def on_fail(self):
        self.fail_timer = pygame.time.get_ticks()
        self.state = FAIL
        sfx.play("miss")

    def _build_item_surfs(self, item):
        """物品圖與背景一樣整張 1920x1080 對齊 (0,0)；名稱與說明固定位置、獨立一層。"""
        self.item_image, self.item_pos = _fit_to_screen(item["image"])
        cx = SCREEN_W // 2
        self.item_surfs = []
        name = _outlined(self.name_font, item["name"], SPEAKER_COLOR)
        y = ITEM_NAME_Y
        self.item_surfs.append((name, (cx - name.get_width() // 2, y)))
        y += name.get_height() + 10
        for ln in _wrap(item["description"], self.desc_font, ITEM_DESC_MAX_W):
            if ln:
                s = _outlined(self.desc_font, ln, TEXT_COLOR, 2)
                self.item_surfs.append((s, (cx - s.get_width() // 2, y)))
            y += self.desc_font.get_linesize() + 8

    # ---------- 更新 ----------
    def update(self, dt_ms, space):
        dt = min(dt_ms, 50) / 1000
        self.t += dt
        if self.state in PHASE1_STATES:
            self.sparkle_t += dt

        if self.state == INTRO:
            if space:
                self.state = READY
                sfx.play("cast")
        elif self.state == READY:
            if space:
                self.state = MOVING
        elif self.state == MOVING:
            self._move_line(dt)
            if space:                                   # 停止判定線，開始收線
                self.state, self.rod_t = REELING, 0.0
                sfx.play("reel")
        elif self.state == REELING:
            self.rod_t += dt
            if self.rod_t * ROD_FPS >= ROD_FRAMES:      # 收線播完才判定
                self._judge()
        elif self.state == ITEM:
            if space:
                self._begin_return()
        elif self.state == FAIL:        # 2 秒內沒按 SPACE 就自動回去；按 SPACE 則立即回去
            waited = pygame.time.get_ticks() - self.fail_timer
            if waited >= FAIL_DISPLAY_MS or (space and waited >= FAIL_SKIP_GUARD_MS):
                self._begin_return()
        elif self.state == RETURN:
            self.rod_t += dt
            if self.rod_t * ROD_FPS >= ROD_FRAMES:
                self._reset_phase1()
                if AUTO_START_AFTER_RETURN:
                    self.state = MOVING

    def can_leave(self):
        return self.state not in (REELING, RETURN)

    def leave(self):
        if self.can_leave():
            sfx.stop_fisherman_sound()
            self.done = True

    def draw_leave_button(self, target, hover):
        if not self.can_leave():
            return
        draw_map_button(target, LEAVE_RECT, hover)

    def _begin_return(self):
        self.state, self.rod_t = RETURN, 0.0
        sfx.play("cast")                                # 反向播放釣竿 = 甩竿

    # ---------- 繪製 ----------
    def _rod_frame(self):
        last = ROD_FRAMES - 1
        if self.state == REELING:
            return min(int(self.rod_t * ROD_FPS), last)
        if self.state == RETURN:
            return last - min(int(self.rod_t * ROD_FPS), last)
        if self.state in (ITEM, FAIL):
            return last
        return 0

    def draw(self, target):
        target.fill((0, 0, 0))
        # 圖層（下到上）：sky → cloud → water → sparkles → dock → rod → 判定條(bar → range → line)
        if self.bg_sky:
            target.blit(self.bg_sky, (0, 0))
        if self.bg_cloud:
            _blit_scroll(target, self.bg_cloud, 0, self.t * CLOUD_SPEED)
        if self.bg_water:
            _blit_scroll(target, self.bg_water, SCREEN_H - self.bg_water.get_height(),
                         self.t * WATER_SPEED, SEAM_OVERLAP)
        sp = self.sparkles[int(self.sparkle_t * SPARKLE_FPS) % SPARKLE_FRAMES]
        if sp:
            target.blit(sp, (0, 0))
        if self.bg_dock:
            target.blit(self.bg_dock, (0, 0))
        rod = self.rod[self._rod_frame()]
        if rod:
            target.blit(rod, (0, 0))

        target.blit(self.bar, self.bar_rect)
        target.blit(self.range_img, (self.bar_rect.left, self.range_y))
        target.blit(self.line_img, (self.line_x, int(self.line_y)))

        # 文字一律最後畫（最上層），不會被物品圖或其他圖層擋住
        if self.state == READY:
            target.blit(self.hint_ready, self.hint_ready.get_rect(midtop=(SCREEN_W // 2, 30)))
        elif self.state == MOVING:
            target.blit(self.hint_moving, self.hint_moving.get_rect(midtop=(SCREEN_W // 2, 30)))
        elif self.state == FAIL:
            target.blit(self.fail_surf, self.fail_surf.get_rect(center=(SCREEN_W // 2, SCREEN_H // 2)))
        elif self.state == ITEM:
            target.blit(self.overlay, (0, 0))
            if self.item_image:
                target.blit(self.item_image, self.item_pos)
            for surf, pos in self.item_surfs:
                target.blit(surf, pos)
            target.blit(self.hint_surf, self.hint_surf.get_rect(bottomright=(SCREEN_W - 40, SCREEN_H - 30)))
        elif self.state == INTRO:
            target.blit(self.overlay, (0, 0))
            y = 220
            for i, surf in enumerate(self.intro_surfs):
                target.blit(surf, surf.get_rect(midtop=(SCREEN_W // 2, y)))
                y += surf.get_height() + (40 if i == 0 else 22)
            y += 40
            target.blit(self.intro_start, self.intro_start.get_rect(midtop=(SCREEN_W // 2, y)))



def play_fishing(screen=None, show_instructions=True, owned=None, needed=None):
    """進行釣魚遊戲，回傳 inventory（list of {"id","name","description"}，包含 owned，可重複）。
    show_instructions：一開始顯示操作說明。owned：已經有的物品名稱 list（可重複）。
    needed：{物品名稱: 需要幾個}（None = 這一輪化學館華容道的 alchemy_scene.required_items()）。
    湊齊 needed 之後又成功釣起一次（＝離散數學老師）、或玩家按「大地圖」（ESC）時返回。"""
    if needed is None:
        from scenes.alchemy_scene import required_items
        needed = required_items()
    if not pygame.get_init():
        pygame.init()
    screen = screen or pygame.display.get_surface()
    if screen is None:
        screen = init_display()

    from scenes import film_puzzle
    game = FishingGame(show_instructions, owned, needed)
    film_font = None
    mouse = (0, 0)
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    pygame.key.stop_text_input()    # 避免中文輸入法吃掉空白鍵
    pygame.event.clear()

    while not game.done:
        dt = clock.tick(60)
        space = False
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            elif handle_window_event(event):
                continue
            elif event.type == pygame.MOUSEMOTION:
                mouse = screen_to_virtual(event.pos, clamp=True) or mouse
            elif event.type == pygame.KEYDOWN and event.key in LEAVE_KEYS:
                game.leave()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and \
                    LEAVE_RECT.collidepoint(screen_to_virtual(event.pos) or (-1, -1)):
                game.leave()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and film_puzzle.state["main"] and \
                    FILM_RECT.collidepoint(screen_to_virtual(event.pos) or (-1, -1)):
                sfx.play("paper")
                film_puzzle.run_film_view()          # 看底片（湊齊了就拼）；拼好的話回大地圖後由 main.py 接劇情
                pygame.event.clear()
                clock.tick()
            elif (event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE) or \
                    (event.type == pygame.TEXTINPUT and event.text == " "):
                space = True            # 同一幀無論收到幾個空白事件，只算一次
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if screen_to_virtual(event.pos) is not None:
                    space = True

        if not game.done:
            game.update(dt, space)
        if game.done:
            sfx.stop_fisherman_sound()
            break

        screen = pygame.display.get_surface()
        game.draw(canvas)
        game.draw_leave_button(canvas, LEAVE_RECT.collidepoint(mouse))
        if film_puzzle.state["main"]:
            if film_font is None:
                film_font = _make_font(28)
            film_puzzle.draw_film_button(canvas, FILM_RECT, FILM_RECT.collidepoint(mouse), film_font)
        _present(screen, canvas)
        pygame.display.flip()

    global last_fished_out
    last_fished_out = game.fished_out
    return game.inventory


# 最近一次 play_fishing 是怎麼結束的：True = 材料湊齊後又釣起一次＝釣到離散數學老師（該播 fishing_quit）；
# False = 按「大地圖」（或 ESC）提早離開（播 fishing_leave）
last_fished_out = False


if __name__ == "__main__":
    init_display()
    inv = play_fishing()
    print("inventory:", [i["name"] for i in inv])
    pygame.quit()