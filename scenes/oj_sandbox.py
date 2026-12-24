"""上機考 OJ 的判題沙盒：真的執行玩家送出的 Python 程式，餵測資、收輸出。

平常由 oj_judge 用「另一個 Python 行程」執行這個檔案（python -I oj_sandbox.py），
從 stdin 收 JSON {"code", "inputs"}，把結果 JSON 寫到 stdout；外層另有總時限，
所以玩家寫出無窮迴圈、超大運算或把記憶體吃光，都只會讓這個子行程被砍掉，不會卡住遊戲。

沙盒限制（每筆測資都是全新的全域環境）：
    - 只能 import ALLOWED_MODULES 裡的標準函式庫（不能 import os / sys / subprocess ...）
    - 拿掉 open / exec / eval / compile / globals 等危險內建函式
    - 執行行數上限 STEP_LIMIT（超過算 TLE）、輸出長度上限 OUTPUT_LIMIT（超過算 Runtime Error）

只用標準函式庫，不 import 遊戲裡的任何模組。
"""
import builtins
import io
import json
import sys

STEP_LIMIT = 200_000          # 每筆測資最多執行幾行
OUTPUT_LIMIT = 64_000         # 每筆測資最多輸出幾個字
ALLOWED_MODULES = {
    "math", "string", "re", "itertools", "functools", "collections", "heapq", "bisect", "operator",
}
BANNED_BUILTINS = {
    "open", "exec", "eval", "compile", "breakpoint", "help", "globals", "locals", "vars",
    "memoryview", "__import__",
}


class _StepLimit(BaseException):
    """繼承 BaseException：玩家程式裡的 `except Exception` 攔不到。"""


class _OutputLimit(BaseException):
    pass


class _LimitedOut(io.StringIO):
    def write(self, s):
        if self.tell() + len(s) > OUTPUT_LIMIT:
            raise _OutputLimit
        return super().write(s)


_real_import = builtins.__import__


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level == 0 and name.split(".")[0] in ALLOWED_MODULES:
        return _real_import(name, globals, locals, fromlist, level)
    raise ImportError(f"import {name} is not allowed on this judge")


def _safe_builtins():
    safe = {k: v for k, v in vars(builtins).items() if k not in BANNED_BUILTINS}
    safe["__import__"] = _safe_import
    return safe


def run_tests(code, inputs):
    """回傳 {"ce": True} 或 {"results": [[輸出, 錯誤], ...]}；錯誤是 None / "TLE" / "RE"。"""
    try:
        compiled = compile(code, "<submission>", "exec")
    except (SyntaxError, ValueError):
        return {"ce": True}
    for m in ALLOWED_MODULES:            # 先在沙盒外載好，玩家 import 時只是拿現成的
        _real_import(m)
    results = [_run_one(compiled, stdin_text) for stdin_text in inputs]
    return {"results": results}


def _run_one(compiled, stdin_text):
    steps = [0]

    def local(frame, event, arg):
        if event == "line":
            steps[0] += 1
            if steps[0] > STEP_LIMIT:
                raise _StepLimit
        return local

    def global_trace(frame, event, arg):
        return local if frame.f_code.co_filename == "<submission>" else None

    old_in, old_out, old_trace = sys.stdin, sys.stdout, sys.gettrace()
    sys.stdin, sys.stdout = io.StringIO(stdin_text), _LimitedOut()
    error = None
    try:
        sys.settrace(global_trace)
        exec(compiled, {"__name__": "__main__", "__builtins__": _safe_builtins()})
    except _StepLimit:
        error = "TLE"
    except SystemExit:
        pass
    except BaseException:           # noqa: BLE001 — 玩家程式的任何錯誤（含輸出過長、記憶體不足）都算 Runtime Error
        error = "RE"
    finally:
        sys.settrace(old_trace)
        out = sys.stdout.getvalue()
        sys.stdin, sys.stdout = old_in, old_out
    return [out, error]


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    result = run_tests(data["code"], data["inputs"])
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
