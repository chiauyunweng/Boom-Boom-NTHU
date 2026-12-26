"""測試用：直接跳到任一個小關卡，玩完（或按左上角「回到標題」）回到選單。

    python debug_levels.py            # 開選單
    python debug_levels.py euler      # 直接進某一關（名稱見下方 LEVELS 的第一欄）

不會寫入 save.json（正式遊戲的存檔點）；回傳值會印在終端機和選單下方。
"""
import sys

import pygame

from scenes import progress, sfx
from scenes.dialogue_scene import (
    FONT_ANTIALIAS, SCREEN_H, SCREEN_W, _make_font, _present, get_virtual_screen,
    handle_window_event, init_display, screen_to_virtual,
)


def _find_room():
    from scenes.exam_scene import run_find_room
    return run_find_room()


def _note():
    from scenes.exam_scene import show_note
    return show_note()


def _oj():
    from scenes.exam_scene import run_computer
    return run_computer()


def _oj_problem(index):
    """NTHU OJ 指定題目：測試時暫時把題庫換成只有這一題，玩完換回來（不改 nthu_oj／oj_judge）。"""
    def run():
        from scenes import oj_judge
        from scenes.exam_scene import run_computer
        import scenes.nthu_oj                              # 先載入（它載入時會用到完整題庫）
        real = oj_judge.PROBLEMS
        oj_judge.PROBLEMS = [real[index]]
        try:
            return run_computer()
        finally:
            oj_judge.PROBLEMS = real
    return run


def _euler():
    from scenes.euler_map import run_euler_map
    return run_euler_map()


def _exam_chapter():
    from scenes.exam_scene import play_exam_chapter
    return play_exam_chapter()




def _walk_free():
    from scenes.campus_map import walk_to
    return walk_to(["化學館", "湖畔碼頭"], start="湖畔碼頭")


def _fishing():
    from scenes.fishing_scene import play_fishing
    return [i["name"] for i in play_fishing()]


def _film():
    from scenes import film_puzzle
    film_puzzle.load({"main": True, "found": "all"})   # 16 塊都有
    return film_puzzle.run_film_puzzle()


def _film_chapter():
    from scenes import film_puzzle
    from main import play_film_chapter
    from scenes import savegame
    film_puzzle.load({"main": True})                     # 剛撿到路上那疊，還缺 4 塊
    real_save, savegame.save = savegame.save, (lambda *a, **k: None)   # 測試不寫入 save.json
    try:
        names, start = play_film_chapter([])
        from scenes.alchemy_scene import play_alchemy_chapter
        return play_alchemy_chapter(names, start=start)       # 拼好後接著找化學館、進化學館
    finally:
        savegame.save = real_save


def _walk_to_lake():
    from scenes import film_puzzle
    from scenes.campus_map import walk_to
    film_puzzle.load(None)
    return walk_to("湖畔碼頭", start="劉炯朗館", companions=True, film=True)


def _alchemy_all():
    from scenes.alchemy_scene import run_alchemy
    return run_alchemy()                    # None = 材料全部都有


def _alchemy_none():
    from scenes.alchemy_scene import run_alchemy
    return run_alchemy([])                  # 一個材料都沒有


def _alchemy_40s():
    from scenes.alchemy_scene import run_alchemy
    return run_alchemy(time_left_sec=40, skip_matching=True)   # 直接華容道、剩 40 秒（10 秒後助教出來散步）


def _alchemy_chapter():
    from scenes.alchemy_scene import play_alchemy_chapter
    return play_alchemy_chapter()


def _selfie():
    from scenes.blackboard_photo import play_blackboard_photo
    return play_blackboard_photo()             # 對話＋小遊戲


def _rhythm():
    from scenes.rhythm_game import run_rhythm
    return run_rhythm()                        # 只有音遊（選難度 Normal／Hard）


def _nailong():
    from scenes.rhythm_game import play_nailong_event
    return play_nailong_event()                # 「我才是奶龍」對話＋音遊


# (指令名稱, 選單文字, 函式)
LEVELS = [
    ("findroom", "八皇后｜找教室", _find_room),
    ("note", "NTHU OJ｜紙條（帳密）", _note),
    ("oj", "NTHU OJ｜隨機一題", _oj),
    *[(f"oj{i + 1}", f"NTHU OJ｜第 {i + 1} 題 {pid}", _oj_problem(i))
      for i, pid in enumerate(["14159", "14160", "14161", "14162", "14163"])],
    ("euler", "一筆畫｜舊紙地圖", _euler),
    ("exam", "上機考｜整章（八皇后→OJ→一筆畫）", _exam_chapter),
    ("walk", "校園地圖｜劉炯朗館 → 湖畔碼頭（狗帶路＋撿底片）", _walk_to_lake),
    ("walkfree", "校園地圖｜自由走（化學館／湖畔碼頭）", _walk_free),
    ("fishing", "成功湖｜釣魚", _fishing),
    ("film", "找底片｜拼圖（16 塊都有）", _film),
    ("filmchapter", "找底片｜整章（撿 4 塊＋拼圖→找化學館）", _film_chapter),
    ("alchemy", "化學館｜配對＋華容道（材料全有）", _alchemy_all),
    ("alchemy0", "化學館｜配對＋華容道（沒有材料）", _alchemy_none),
    ("alchemy40", "化學館｜華容道從剩 40 秒開始（測助教）", _alchemy_40s),
    ("alchemychapter", "化學館｜整章（含大地圖、回去釣魚）", _alchemy_chapter),
    ("selfie", "綜四｜黑板前自拍", _selfie),
    ("rhythm", "大草坪｜奶龍音遊（選難度）", _rhythm),
    ("nailong", "大草坪｜我才是奶龍（對話＋音遊）", _nailong),
]

ROW_H, ROW_W = 64, 880
TOP = 150


def _row_rect(i):
    col, row = divmod(i, 12)
    return pygame.Rect(50 + col * (ROW_W + 60), TOP + row * (ROW_H + 12), ROW_W, ROW_H)


def run_level(key):
    name, label, fn = next(l for l in LEVELS if l[0] == key)
    print(f"--- 測試：{label} ---")
    try:
        result = fn()
        msg = f"{label} → 回傳 {result!r}"
    except progress.JumpTo as e:            # 左上角「回到標題」或劇情分支：回選單
        msg = f"{label} → 中途離開（{e.target}）"
    if pygame.mixer.get_init():
        pygame.mixer.stop()
    from scenes import music
    music.play("none")
    pygame.key.stop_text_input()
    pygame.event.clear()
    print(msg)
    return msg


def menu():
    canvas = get_virtual_screen()
    clock = pygame.time.Clock()
    title_font, font, small = _make_font(56), _make_font(32), _make_font(30)
    mouse = (0, 0)
    last = "點一關開始；也可以按每項前面的按鍵。Esc 離開。"
    keys = "1234567890qwertyuiopasdfghjkl"
    while True:
        clock.tick(60)
        chosen = None
        try:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return
                if handle_window_event(event):
                    continue
                if event.type == pygame.MOUSEMOTION:
                    mouse = screen_to_virtual(event.pos, clamp=True)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    pos = screen_to_virtual(event.pos)
                    if pos:
                        chosen = next((l[0] for i, l in enumerate(LEVELS) if _row_rect(i).collidepoint(pos)), None)
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return
                    idx = keys.find(event.unicode) if event.unicode else -1
                    if 0 <= idx < len(LEVELS):
                        chosen = LEVELS[idx][0]
        except progress.JumpTo:                 # 選單上按「回到標題」等：留在選單
            continue
        if chosen:
            sfx.play("pickup")
            last = run_level(chosen)
            continue

        canvas.fill((24, 28, 40))
        t = title_font.render("關卡測試選單", FONT_ANTIALIAS, (255, 230, 150))
        canvas.blit(t, t.get_rect(midtop=(SCREEN_W // 2, 60)))
        for i, (_, label, _) in enumerate(LEVELS):
            r = _row_rect(i)
            hov = r.collidepoint(mouse)
            pygame.draw.rect(canvas, (70, 90, 150) if hov else (45, 55, 85), r, border_radius=12)
            pygame.draw.rect(canvas, (255, 230, 150) if hov else (120, 130, 170), r, 3, border_radius=12)
            canvas.blit(font.render(f"{keys[i]}.  {label}", FONT_ANTIALIAS, (255, 255, 255)),
                        (r.x + 24, r.centery - font.get_height() // 2))
        m = small.render(last, FONT_ANTIALIAS, (200, 200, 200))
        canvas.blit(m, m.get_rect(midbottom=(SCREEN_W // 2, SCREEN_H - 50)))
        _present(pygame.display.get_surface(), canvas)
        pygame.display.flip()


def main():
    init_display("Boom Boom NTHU - 關卡測試")
    sfx.preload()
    if len(sys.argv) > 1:
        key = sys.argv[1]
        if key not in [l[0] for l in LEVELS]:
            print("可用的關卡：", ", ".join(l[0] for l in LEVELS))
        else:
            run_level(key)
    menu()
    pygame.quit()


if __name__ == "__main__":
    main()
