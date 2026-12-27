"""全域設定：語言（zh / en）與難度（normal / hard），存在專案根目錄的 settings.json（不進版控）。

    from scenes import settings
    settings.lang()                 # "zh" / "en"
    settings.difficulty()           # "normal" / "hard"
    settings.diff("alchemy_time_sec")   # 依目前難度取參數（見下面 DIFFICULTY）

標題畫面「設定」與遊戲中左上角齒輪都會改這裡；改完立刻存檔。
各小遊戲在「進關時」讀一次難度參數（中途切換，下一次進關才生效）。
"""
import json
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "settings.json"

LANGS = ("zh", "en")
DIFFICULTIES = ("normal", "hard")

# ---------------- 難度參數（調難度就改這張表） ----------------
# 每個 key 都要在 normal / hard 兩邊各有一個值。
DIFFICULTY = {
    "normal": {
        "find_room_sec": 60,          # 上機考｜找教室限時（秒）
        "seat_penalty_sec": 5,        # 上機考｜點錯座位扣秒
        "oj_time_sec": 300,           # 上機考｜NTHU OJ 限時（秒）；助教提示時間點會等比例縮放
        "alchemy_time_sec": 180,      # 化學館｜配對＋華容道限時（秒）
        "fishing_line_speed": 700,    # 成功湖｜判定線速度（px/秒）
        "fishing_range_scale": 1.0,   # 成功湖｜判定範圍高度倍率
        "selfie_sec": 60,             # 綜四｜黑板前自拍限時（秒）
        "rhythm_default": "normal",   # 大草坪｜奶龍音遊預設選的譜面難度（選單裡還是可以改）
    },
    "hard": {
        "find_room_sec": 45,
        "seat_penalty_sec": 8,
        "oj_time_sec": 225,
        "alchemy_time_sec": 135,
        "fishing_line_speed": 950,
        "fishing_range_scale": 0.7,
        "selfie_sec": 45,
        "rhythm_default": "hard",
    },
}
# ----------------------------------------------------------------

_state = {"lang": "zh", "difficulty": "normal"}
_loaded = False
_listeners = []


def _load():
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("lang") in LANGS:
        _state["lang"] = data["lang"]
    if data.get("difficulty") in DIFFICULTIES:
        _state["difficulty"] = data["difficulty"]


def _save():
    try:
        PATH.write_text(json.dumps(_state, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        print(f"[settings] 存檔失敗：{e}")


def lang():
    _load()
    return _state["lang"]


def is_en():
    return lang() == "en"


def difficulty():
    _load()
    return _state["difficulty"]


def set_lang(value):
    _load()
    if value in LANGS and value != _state["lang"]:
        _state["lang"] = value
        _save()
        for fn in list(_listeners):
            fn()


def set_difficulty(value):
    _load()
    if value in DIFFICULTIES and value != _state["difficulty"]:
        _state["difficulty"] = value
        _save()


def on_lang_change(fn):
    """語言切換時呼叫 fn()（用來清掉預先算好的文字快取）。"""
    _listeners.append(fn)


def diff(key):
    """目前難度的參數值。"""
    return DIFFICULTY[difficulty()][key]
