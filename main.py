import sys
import pygame
import achievements
from scenes.dialogue_scene import init_display, play_dialogue
from scenes import alchemy_scene
from scenes.alchemy_scene import play_alchemy_chapter
from scenes import campus_map
from scenes.campus_map import FILM_SOLVED, walk_to
from scenes.fishing_scene import play_fishing
from scenes.exam_scene import play_exam_chapter
from scenes.title_scene import run_ending, run_title
from scenes import euler_map, film_puzzle, fishing_scene, music, progress, savegame, sfx


def play_game(start_chapter="opening", inventory_names=None, exam_fails=0, film=None, plan=None):
  """從 start_chapter 開始玩完整劇情，回傳達成的結局：True（成功）、False（失敗）、"tle"（TLE 結局）。
  每進入一個新章節就自動存檔（scenes/savegame.py），標題畫面可從存檔點繼續。
  film：底片碎片狀態（存檔裡的，film_puzzle.dump() 格式）。
  plan：這一輪化學館華容道的盤面與物品（存檔裡的）；從釣魚以前開始玩就重抽。"""
  chapter = savegame.CHAPTERS.index(start_chapter)
  inventory_names = list(inventory_names or [])
  film_puzzle.load(film if chapter >= savegame.CHAPTERS.index("film") else None)
  film_puzzle.on_change = None
  if chapter <= savegame.CHAPTERS.index("fishing"):
    alchemy_scene.new_plan()                                      # 新的一輪：先決定化學館要哪些物品、各幾個
  else:
    alchemy_scene.set_plan(plan)                                  # 從存檔繼續：沿用（舊存檔沒有就重抽）

  if chapter <= 0:
    progress.set_current("opening")
    play_dialogue("dialogues/dialogue_crash.json")
    play_dialogue("dialogues/dialogue_confrontation.json")

  # 上機考
  #   找教室(60s) → 紙條（OJ 帳密）→ NTHU OJ 登入、選題、修 bug(300s)；All Accepted 獲得「文件」道具
  #   失敗（超時）累計達 exam_scene.TLE_ENDING_FAILS 次（目前 3 次）→ 強制進 TLE 結局「二退程設」
  if chapter <= 1:
    savegame.save("exam", exam_fails=exam_fails)
    progress.set_current("exam")
    item = play_exam_chapter(exam_fails, on_fail=lambda n: savegame.save("exam", exam_fails=n))
    if item is None:
      return play_tle_ending()

  # 釣魚：考完從劉炯朗館出發，巧巧和牛排帶路走到成功湖（校園地圖）
  #   路上會自動撿到大部分的底片（film_first_piece）；物品可以重複釣到，隨時可以離開
  #   湊齊化學館華容道要的物品與數量（alchemy_scene.required_items()）之後，下一次釣起來的是離散數學老師 → fishing_quit
  if chapter <= 2:
    savegame.save("fishing")
    progress.set_current("fishing")
    play_dialogue("dialogues/fishing_intro.json")
    walk_to("湖畔碼頭", start="劉炯朗館", companions=True, film=True)
    play_dialogue("dialogues/fishing_arrive.json")
    inventory = play_fishing()                                    # 湊齊後再釣到老師、或按「大地圖」返回（之後在大地圖上可以去化學館或回湖畔碼頭）
    inventory_names = [item["name"] for item in inventory]
    if fishing_scene.last_fished_out:                             # 湊齊後又釣起一次 → 離散數學老師
      play_dialogue("dialogues/fishing_quit.json")
    else:                                                         # 按「大地圖」提早離開
      play_dialogue("dialogues/fishing_leave.json")

  # 找底片：在大地圖上撿齊散落的碎片（也可以回湖畔碼頭補釣）→ 拼好底片 → film_complete
  start = "湖畔碼頭"
  if chapter <= 3:
    if not film_puzzle.state["main"]:                             # 從存檔／跳轉進來時，路上那疊已經撿過了
      film_puzzle.collect_main()
    inventory_names, start = play_film_chapter(inventory_names)

  # 化學館 + 結局：find_clue → 大地圖找化學館（箭頭晚 60 秒出現）→ device → 剪影配對 → 華容道（限時 3 分鐘）
  #   成功 → alchemy_succeed → ending_succeed；時間到 → alchemy_failed
  film_puzzle.state["solved"] = True
  film_puzzle.on_change = None
  savegame.save("alchemy", inventory_names, film=film_puzzle.dump())
  progress.set_current("alchemy")
  success = play_alchemy_chapter(inventory_names, start=start,
                                 on_items_changed=lambda names: savegame.save("alchemy", names, film=film_puzzle.dump()))
  if success:
    savegame.mark_completed("alchemy", "ending_succeed")
    savegame.clear()                                              # 成功結局：這一輪結束
  else:
    savegame.mark_completed("ending_failed")                      # 失敗：存檔留在化學館開頭
  return success


def play_film_chapter(inventory_names):
  """找底片：大地圖上撿齊 4 塊散落的碎片並拼好底片；湖畔碼頭可以回去補釣。
  回傳 (最新的物品名稱, 拼好時在大地圖上的位置)。撿碎片、拼圖、補釣都會即時存檔。"""
  names = list(inventory_names)

  def save():
    savegame.save("film", names, film=film_puzzle.dump())

  film_puzzle.on_change = save
  save()
  progress.set_current("film")
  start, result = "湖畔碼頭", None
  while not film_puzzle.state["solved"]:
    result = walk_to(["湖畔碼頭"], start=start, film=True,
                     arrow_delay={"湖畔碼頭": float("inf")})          # 找底片時不指著成功湖
    if result == FILM_SOLVED:
      break
    music.play("lake")                                            # 走進湖畔碼頭：補釣
    names = [item["name"] for item in play_fishing(show_instructions=False, owned=names)]
    save()
    if fishing_scene.last_fished_out:
      play_dialogue("dialogues/fishing_quit.json")
    start = "湖畔碼頭"
  film_puzzle.on_change = None
  play_dialogue("dialogues/film_complete.json")
  return names, campus_map.last_pos if result == FILM_SOLVED else "湖畔碼頭"


def play_tle_ending():
  """上機考 TLE 結局：這一輪結束（清除存檔）。"""
  progress.set_current("ending_tle")
  savegame.mark_completed("ending_tle")
  savegame.clear()
  play_dialogue("dialogues/ending_tle.json")
  achievements.unlock("ta_no_empathy")                            # 成就「程設一助教沒有同理心」
  return "tle"


def play_jump(target):
  """劇情進度面板選了 target：章節從開頭開始玩；結局直接重看（不影響存檔）。回傳是否為成功結局。"""
  if target == "ending_succeed":
    progress.set_current(target)
    play_dialogue("dialogues/alchemy_succeed.json")
    play_dialogue("dialogues/ending_succeed.json")
    return True
  if target == "ending_failed":
    progress.set_current(target)
    play_dialogue("dialogues/alchemy_failed.json")
    return False
  if target == "ending_tle":
    progress.set_current(target)
    play_dialogue("dialogues/ending_tle.json")
    achievements.unlock("ta_no_empathy")
    return "tle"
  sfx.reset_fisherman_heard()                                     # 從某一章重新開始：漁夫語音重新算
  if target in ("opening", "exam"):
    euler_map.clear_marks()                                       # 舊紙地圖上畫過的記號
  if target == "opening":
    savegame.clear()
    return play_game()
  # 跳到後面的章節：重抽這一輪的華容道，前面章節的道具剛好補齊
  plan = alchemy_scene.new_plan() if target in ("film", "alchemy") else None
  inventory = alchemy_scene.full_inventory() if plan else []
  film = {"main": True, "solved": target == "alchemy"} if target in ("film", "alchemy") else None
  return play_game(target, inventory, film=film, plan=plan)


def _stop_scene_sounds():
  """跳轉時停掉上一個場景還在響的音效（警報、倒數、漁夫語音）。"""
  sfx.stop_fisherman_sound()
  if pygame.mixer.get_init():
    pygame.mixer.stop()
  pygame.event.clear()


def main():
  import ctypes
  try:
    ctypes.windll.user32.SetProcessDPIAware()   # 避免 Windows 縮放把視窗放大到超出螢幕
  except Exception:
    pass

  # 依據當前螢幕解析度建立 16:9 自適應可縮放視窗，所有內容繪製在 1920x1080 虛擬畫布上
  screen = init_display("Boom Boom NTHU")
  sfx.preload()   # 先合成好所有音效，避免第一次播放時卡頓

  # 標題 → 整段遊戲 → 結尾畫面；結尾選「回到標題」回到標題畫面（有存檔時可「繼續遊戲」）
  #   任何畫面（包含標題、結尾）在左上角劇情進度面板確認跳轉、或按「回到標題」，都會丟出 progress.JumpTo 到這裡
  jump = None
  while True:
    try:
      if jump:
        print(f"--- 跳到：{savegame.CHAPTER_NAMES[jump]} ---")
        target, jump = jump, None
        success = play_jump(target)
      else:
        save = savegame.load()
        progress.set_current(save["chapter"] if save else None, on_title=True)
        choice = run_title()
        if choice == "quit":
          break
        if choice == "continue" and (data := savegame.load()):
          print(f"--- 從存檔繼續：{savegame.CHAPTER_NAMES[data['chapter']]} ---")
          sfx.reset_fisherman_heard(data["fisherman_heard"])
          success = play_game(data["chapter"], data["inventory"], data["exam_fails"], data["film"], data["plan"])
        else:
          print("--- 遊戲開始 ---")
          savegame.clear()
          euler_map.clear_marks()
          sfx.reset_fisherman_heard()
          success = play_game()
      progress.set_current(None)
      if run_ending(success) == "quit":
        break
    except progress.JumpTo as e:
      _stop_scene_sounds()
      jump = None if e.target == "title" else e.target          # "title"：左上角「回到標題」

  print("--- 遊戲結束 ---")
  pygame.quit()
  sys.exit()


if __name__ == "__main__":
  main()