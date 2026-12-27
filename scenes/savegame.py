"""章節存檔點：每進入一個新章節就自動存檔，標題畫面可「繼續遊戲」。

兩份檔案（都在專案根目錄，已加入 .gitignore）：
    save.json      這一輪的進度：{"chapter": "fishing", "inventory": [...], "exam_fails": 0, "film": {...}, "plan": {...}}
                   inventory 是物品名稱 list，同一種物品可以出現好幾次（釣魚可以重複釣到）。
                   plan 是這一輪化學館華容道的盤面與物品（scenes/alchemy_scene.py 的 get_plan()），釣魚就照它算要釣什麼。
                   film 是底片碎片的收集狀態（scenes/film_puzzle.py：撿到哪些、拼好沒有、拼到一半的盤面）
                   成功結局、TLE 結局後刪除；化學館失敗會保留，下次從化學館開頭重來。
                   exam_fails 是這一輪上機考累計失敗次數（達 exam_scene.TLE_ENDING_FAILS 次進 TLE 結局，目前 3 次），中途關掉也會保留。
    progress.json  永久紀錄：{"completed": ["opening", "exam", ...]}
                   過完的章節、看過的結局，重新開始也不會消失（給劇情進度面板 scenes/progress.py 用）。

用法：
    from scenes import savegame
    savegame.save("fishing", inventory)    # 進入釣魚章節前存檔（同時記錄前一章已過完）
    data = savegame.load()                 # 沒有存檔回傳 None
    savegame.clear()
"""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SAVE_PATH = BASE_DIR / "save.json"
PROGRESS_PATH = BASE_DIR / "progress.json"

# 章節順序（存檔點）。opening 沒有存檔點：還沒進到上機考就關掉，等於從頭開始
CHAPTERS = ["opening", "exam", "fishing", "film", "alchemy"]
CHAPTER_NAMES = {
    "opening": "開場",
    "exam": "上機考",
    "fishing": "釣魚",
    "film": "找底片",
    "alchemy": "化學館",
    "ending_succeed": "成功結局",
    "ending_failed": "失敗結局",
    "ending_tle": "TLE結局",
}
ENDING_IDS = ["ending_succeed", "ending_failed", "ending_tle"]


def _read(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"[savegame] 讀不到 {path.name}（當作沒有存檔）：{e}")
        return None


def _write(path, data):
    """先寫暫存檔再取代，寫到一半當機也不會弄壞原本的存檔。"""
    tmp = path.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError as e:
        print(f"[savegame] 存檔失敗：{e}")


# ---------------- 這一輪的存檔 ----------------
def load():
    """回傳 {"chapter": 章節id, "inventory": [道具名稱, ...], "exam_fails": 次數, "film": 底片碎片狀態或 None}；
    沒有（或壞掉的）存檔回傳 None。"""
    data = _read(SAVE_PATH)
    if not data or data.get("chapter") not in CHAPTERS[1:]:
        return None
    inventory = data.get("inventory") or []
    fails = data.get("exam_fails", 0)
    return {"chapter": data["chapter"],
            "inventory": [str(x) for x in inventory if isinstance(x, str)],
            "exam_fails": fails if isinstance(fails, int) and fails >= 0 else 0,
            "film": data.get("film") if isinstance(data.get("film"), dict) else None,
            "plan": data.get("plan") if isinstance(data.get("plan"), dict) else None,
            "fisherman_heard": [str(x) for x in data.get("fisherman_heard") or [] if isinstance(x, str)]}


def save(chapter, inventory=None, exam_fails=0, film=None):
    """進入 chapter 前呼叫：存檔，並把它之前的章節記成「已過完」。film：底片碎片狀態（film_puzzle.dump()）。"""
    from scenes import alchemy_scene, sfx            # 這一輪的華容道計畫、聽過的漁夫語音一起存
    _write(SAVE_PATH, {"chapter": chapter, "inventory": list(inventory or []), "exam_fails": exam_fails,
                       "film": film, "plan": alchemy_scene.get_plan(),
                       "fisherman_heard": sorted(sfx.played_fisherman_sounds)})
    idx = CHAPTERS.index(chapter)
    mark_completed(*CHAPTERS[:idx])


def clear():
    try:
        SAVE_PATH.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        print(f"[savegame] 刪除存檔失敗：{e}")


def reset_all():
    """還原所有遊戲進度：刪掉這一輪的存檔與永久紀錄（劇情進度面板會回到全部 ？？？）。"""
    clear()
    _write(PROGRESS_PATH, {"completed": []})


# ---------------- 永久紀錄 ----------------
def completed():
    data = _read(PROGRESS_PATH) or {}
    return set(data.get("completed") or [])


def mark_completed(*ids):
    done = completed()
    if set(ids) <= done:
        return
    done.update(ids)
    order = CHAPTERS + ENDING_IDS
    _write(PROGRESS_PATH, {"completed": sorted(done, key=lambda x: order.index(x) if x in order else 99)})
