"""中英文切換：中文原文當 key，英文放在 lang/en.json。

    from scenes.i18n import tr
    tr("開始遊戲")          # 中文模式原樣回傳；英文模式回傳 "Start Game"

- dialogue_scene._make_font 建出來的字型，render() / size() 會自動先 tr()，
  所以大部分 UI 文字不用改程式，只要在 en.json 補上翻譯。
- en.json 的 key 可以有 {} / {n} 佔位（對應程式裡的 f-string / format），
  例如 "存檔：{}": "Save: {}"；英文裡也可以用 {0} {1} 調換順序。佔位裡的值會再翻譯一次（例如章節名）。
- 多行文字（含 \\n）整段找不到時，會一行一行找。
- 找不到翻譯就顯示中文原文（並在終端機印一次 [i18n] missing，方便補翻譯）。
- 對話 JSON 用每句的 "text_en" / "speaker_en"（沒有就退回 tr()）。
"""
import json
import re
from pathlib import Path

from scenes import settings

PATH = Path(__file__).resolve().parent.parent / "lang" / "en.json"
CJK = re.compile(r"[\u3000-\u303f\u3100-\u312f\u3400-\u9fff\uff00-\uff60\uffe0-\uffef]")   # 不含半形片假名（顏文字的 ･）
_PH = re.compile(r"\{(\w*)\}")

_table = None
_templates = []          # (regex, zh 佔位名稱 list, en 模板)
_cache = {}
_missing = set()


def _load():
    global _table
    if _table is not None:
        return
    try:
        _table = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"[i18n] 讀不到 {PATH}：{e}")
        _table = {}
    _table.pop("_comment", None)
    for zh, en in _table.items():
        names = _PH.findall(zh)
        if not names:
            continue
        parts = _PH.split(zh)[::2]                      # 佔位之間的固定文字
        pattern = "(.+?)".join(re.escape(p) for p in parts)
        _templates.append((sum(map(len, parts)), re.compile(f"^{pattern}$", re.S), names, en))
    _templates.sort(key=lambda t: -t[0])                # 固定文字越多的先比（「目標：{}」比「{}：{}」優先）


def _fill(names, groups, en):
    seq = iter(range(len(groups)))

    def rep(m):
        key = m.group(1)
        if key == "":
            i = next(seq, None)
        elif key.isdigit():
            i = int(key)
        else:
            i = names.index(key) if key in names else None
        return tr(groups[i]) if i is not None and i < len(groups) else m.group(0)
    return _PH.sub(rep, en)


def _lookup(text):
    if text in _table:
        return _table[text]
    for _fixed, rx, names, en in _templates:
        m = rx.match(text)
        if m:
            return _fill(names, m.groups(), en)
    return None


def tr(text):
    """英文模式下把中文翻成英文；中文模式或沒有中文字就原樣回傳。"""
    if not text or not isinstance(text, str) or not settings.is_en() or not CJK.search(text):
        return text
    hit = _cache.get(text)
    if hit is not None:
        return hit
    _load()
    out = _lookup(text)
    if out is None and "\n" in text:
        out = "\n".join(tr(ln) for ln in text.split("\n"))
    if out is None:
        stripped = text.strip()
        if stripped != text and stripped:
            inner = tr(stripped)
            if inner != stripped:
                out = text.replace(stripped, inner)
    if out is None:
        if text not in _missing:
            _missing.add(text)
            print(f"[i18n] missing: {text!r}")
        out = text
    _cache[text] = out
    return out


def pick(zh, en):
    """程式裡直接寫兩種語言時用：pick("開始", "Start")。"""
    return en if settings.is_en() else zh


def missing():
    return sorted(_missing)
