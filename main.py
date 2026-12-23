import sys
import pygame
import achievements
from scenes.dialogue_scene import init_display, play_dialogue
from scenes.alchemy_scene import play_alchemy_chapter
from scenes.campus_map import walk_to
from scenes.fishing_scene import ITEMS as FISHING_ITEMS, play_fishing
from scenes.exam_scene import play_exam_chapter
from scenes.title_scene import run_ending, run_title
from scenes import fishing_scene, progress, savegame, sfx


def play_game(start_chapter="opening", inventory_names=None, exam_fails=0):
  """從 start_chapter 開始玩完整劇情，回傳達成的結局：True（成功）、False（失敗）、"tle"（TLE 結局）。
  每進入一個新章節就自動存檔（scenes/savegame.py），標題畫面可從存檔點繼續。"""
  chapter = savegame.CHAPTERS.index(start_chapter)
  inventory_names = list(inventory_names or [])

  if chapter <= 0:
    progress.set_current("opening")
    play_dialogue("dialogues/dialogue_crash.json")
    play_dialogue("dialogues/dialogue_confrontation.json")

  # 上機考
  #   找教室(60s) → 紙條（OJ 帳密）→ NTHU OJ 登入、選題、修 bug(300s)；All Accepted 獲得「文件」道具
  #   失敗（超時）累計達 exam_scene.TLE_ENDING_FAILS 次（目前 1 次）→ 強制進 TLE 結局「二退程設」
  if chapter <= 1:
    savegame.save("exam", exam_fails=exam_fails)
    progress.set_current("exam")
    item = play_exam_chapter(exam_fails, on_fail=lambda n: savegame.save("exam", exam_fails=n))
    if item is None:
      return play_tle_ending()

  # 釣魚：考完從劉炯朗館出發，巧巧和牛排帶路走到成功湖（校園地圖）
  #   不用釣完全部物品也可以離開；材料不夠的話，化學館裡可以再回來補釣
  if chapter <= 2:
    savegame.save("fishing")
    progress.set_current("fishing")
    play_dialogue("dialogues/fishing_intro.json")
    walk_to("湖畔碼頭", start="劉炯朗館", companions=True)
    play_dialogue("dialogues/fishing_arrive.json")
    inventory = play_fishing()                                    # 釣完全部、或按「大地圖」返回（之後在大地圖上可以去化學館或回湖畔碼頭）
    inventory_names = [item["name"] for item in inventory]
    if fishing_scene.last_fished_out:                             # 全部釣完後又釣一次 → 離散數學老師
      play_dialogue("dialogues/fishing_quit.json")
    else:                                                         # 按「大地圖」提早離開
      play_dialogue("dialogues/fishing_leave.json")

  # 化學館 + 結局：find_clue → device → 剪影配對 → 華容道（限時 3 分鐘）
  #   成功 → alchemy_succeed → ending_succeed；時間到 → alchemy_failed
  savegame.save("alchemy", inventory_names)
  progress.set_current("alchemy")
  success = play_alchemy_chapter(inventory_names,
                                 on_items_changed=lambda names: savegame.save("alchemy", names))
  if success:
    savegame.mark_completed("alchemy", "ending_succeed")
    savegame.clear()                                              # 成功結局：這一輪結束
  else:
    savegame.mark_completed("ending_failed")                      # 失敗：存檔留在化學館開頭
  return success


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
  if target == "opening":
    savegame.clear()
    return play_game()
  # 跳到後面的章節：前面章節的道具自動補齊（釣魚一定會釣完全部物品）
  inventory = [name for _, _, name in FISHING_ITEMS] if target == "alchemy" else []
  return play_game(target, inventory)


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
          success = play_game(data["chapter"], data["inventory"], data["exam_fails"])
        else:
          print("--- 遊戲開始 ---")
          savegame.clear()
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