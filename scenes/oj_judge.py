"""上機考 NTHU OJ 的題庫與判題（純邏輯，不含繪圖）。

每次進 OJ 關卡由 nthu_oj 用 random.choice(PROBLEMS) 抽一題。每題是一個 dict：
    problem_id      題號
    title           題目名稱
    buggy_code      編輯框裡的預設程式（埋了 1～2 個 bug）
    bug_note        Submit 頁上方的一句提示（不爆雷）
    hints           三階段 TA 提示：[輕（方向）, 中（行號）, 強（直接給改法）]
    tests           [(stdin, 預期輸出), ...]，10 筆
    check_solution  check_solution(code) → 是否修好（真的跑全部測資；多餘空白、換行、不同寫法都不影響）
    solution_code   一個能過的寫法（只給開發者對照，遊戲裡不會顯示）

判題是真的把玩家的程式拿來跑（在 oj_sandbox 的受限子行程裡，有時限），比對的是輸出，
不是程式碼長得像不像模板：把模板全刪掉重寫（例如改用 reversed()）也會過。
比對輸出時忽略行尾空白、開頭與結尾的空行。
判定：語法錯 Compile Error、超時 Time Limit Exceeded、全對 All Accepted、
     有執行錯誤 Runtime Error、其他 Not Accepted (通過數/10)。

用法：
    from scenes import oj_judge
    p = random.choice(oj_judge.PROBLEMS)
    oj_judge.judge(code, p)   # {"verdict": "AC", "passed": 10, "total": 10, "label": "All Accepted (10/10)"}
    job = oj_judge.Job(code, p); job.done(); job.result   # 背景判題，不卡畫面
    p["check_solution"](code) # True / False
"""
import json
import random
import subprocess
import sys
import threading
from pathlib import Path


def caesar(text, shift):
    """大寫字母往後移 shift 格，其他字元不變。"""
    return "".join(chr((ord(c) - 65 + shift) % 26 + 65) if "A" <= c <= "Z" else c for c in text)


# ---------------- 題庫 ----------------
# 每題的 tests 由 _make_tests 用固定亂數種子產生，每次執行都一樣；行號提示對應 buggy_code 的行號

def _caesar_tests():
    plains = [
        (3, "THE SECRET FILE IS IN DELTA 107"), (1, "HELLO NTHU"), (25, "BOOM BOOM"),
        (13, "ATTACK AT DAWN"),            # key = 13 時往前往後移一樣：沒修好方向也會過這一筆
        (7, "PASSWORD IS NOT 1234"), (4, "XYZ ZOO"), (10, "MEET ME AT THE LIBRARY"),
        (29, "WRAP AROUND"), (18, "OPEN THE FOLDER"), (6, "I2P IS FUN"),
    ]
    return [(f"{k}\n{caesar(p, k)}\n", p) for k, p in plains]


def _mirror_tests():
    words = ["drowssap", "1ATLED", "!olleh", "X", "ab", "racecar", "tpyrced eht elif",
             "70162113s", "UHTN mooB", "?ti si erehw"]
    return [(w + "\n", w[::-1]) for w in words]


def _checksum_tests():
    rng = random.Random(14161)
    out = []
    for n in (1, 3, 5, 8, 10, 2, 6, 12, 4, 7):
        a = [rng.randint(1, 999) for _ in range(n)]
        out.append((f"{n}\n{' '.join(map(str, a))}\n", str(sum(a) % 100)))
    return out


def _filter_tests():
    msgs = ["xxA1b2C3yy", "noise!!K-E-Y??", "aBcDeF", "123abc", "Delta107room", "s1i2l3e4n5t",
            "THE#file@IS%here", "lowercaseonly", "Q", "m@p_2_LIB-x"]
    return [(m + "\n", "".join(c for c in m if c.isupper() or c.isdigit())) for m in msgs]


def _clock_tests():
    cases = [(10, 3), (2, 5), (0, 1), (23, 23), (5, 48), (12, 100), (7, 0), (1, 25), (18, 30), (3, 3)]
    return [(f"{h}\n{k}\n", str((h - k) % 24)) for h, k in cases]


PROBLEMS = [
    {
        "problem_id": "14159",
        "title": "Decrypt the Secret File",
        "bug_note": "提示：這份程式有 2 個小 bug：一個讓它連編譯都過不了，一個讓解出來的還是亂碼。",
        "buggy_code": """\
# 14159 - Decrypt the Secret File
# 每個大寫字母都被往後移了 key 格（Z 的下一個是 A），把它移回來就能解密。
def decrypt(text, key):
    result = ""
    for ch in text:
        if ch.isupper()
            result += chr((ord(ch) - ord('A') + key) % 26 + ord('A'))
        else:
            result += ch
    return result

key = int(input())
text = input()
print(decrypt(text, key))
""",
        "fixes": [("ch.isupper()\n", "ch.isupper():\n"), ("+ key)", "- key)")],
        "hints": [
            "字母要「移回來」，也檢查少打的符號！",
            "看第 6、7 行：少了什麼？方向對嗎？",
            "第 6 行補「:」，第 7 行改「- key」！",
        ],
        "tests": _caesar_tests(),
    },
    {
        "problem_id": "14160",
        "title": "Mirror the Password",
        "bug_note": "提示：這份程式有 1 個小 bug：印出來的密碼好像少了一個字。",
        "buggy_code": """\
# 14160 - Mirror the Password
# 密碼被鏡像寫反了：把輸入的字串整個倒過來印出。
def mirror(s):
    result = ""
    for i in range(len(s) - 1, 0, -1):
        result += s[i]
    return result

s = input()
print(mirror(s))
""",
        "fixes": [("range(len(s) - 1, 0, -1)", "range(len(s) - 1, -1, -1)")],
        "hints": [
            "倒著印時，迴圈範圍對嗎？",
            "第 5 行的 range 漏掉了第一個字！",
            "第 5 行 range 的終點 0 改成 -1！",
        ],
        "tests": _mirror_tests(),
    },
    {
        "problem_id": "14161",
        "title": "Checksum of the Archive",
        "bug_note": "提示：這份程式有 2 個小 bug：算出來的校驗碼總是對不上。",
        "buggy_code": """\
# 14161 - Checksum of the Archive
# 校驗碼 = 所有數字的總和 % 100。第一行是 n，第二行是 n 個整數。
n = int(input())
a = list(map(int, input().split()))
total = 1
for i in range(len(a) - 1):
    total += a[i]
print(total % 100)
""",
        "fixes": [("total = 1", "total = 0"), ("range(len(a) - 1)", "range(len(a))")],
        "hints": [
            "總和從幾開始？每個數都有加到嗎？",
            "看第 5 行初始值和第 6 行 range！",
            "改成「total = 0」和「range(len(a))」！",
        ],
        "tests": _checksum_tests(),
    },
    {
        "problem_id": "14162",
        "title": "Filter the Noise",
        "bug_note": "提示：這份程式有 2 個小 bug，都藏在同一個判斷條件裡。",
        "buggy_code": """\
# 14162 - Filter the Noise
# 檔名混進了雜訊：只保留「大寫英文字母」和「數字」，其他字元全部丟掉。
s = input()
clean = ""
for ch in s:
    if ch.islower() and ch.isdigit():
        clean += ch
print(clean)
""",
        "fixes": [("ch.islower() and ch.isdigit()", "ch.isupper() or ch.isdigit()")],
        "hints": [
            "要留大寫「或」數字，檢查判斷條件！",
            "第 6 行：小寫？and？都怪怪的。",
            "第 6 行改成「ch.isupper() or ch.isdigit()」！",
        ],
        "tests": _filter_tests(),
    },
    {
        "problem_id": "14163",
        "title": "Rewind the Timestamp",
        "bug_note": "提示：這份程式有 2 個小 bug：算出來的時間方向不對，有時還會超過 23 點。",
        "buggy_code": """\
# 14163 - Rewind the Timestamp
# 時間戳記被往後調了 k 小時。輸入 h（0~23）和 k，輸出原本的時間（0~23）。
h = int(input())
k = int(input())
original = h + k
print(original)
""",
        "fixes": [("h + k", "(h - k) % 24")],
        "hints": [
            "要往回調，答案還得在 0~23！",
            "第 5 行：加還是減？要不要 % 24？",
            "第 5 行改成「(h - k) % 24」！",
        ],
        "tests": _clock_tests(),
    },
]

# 英文模式：預設程式裡的中文註解換成這些（一行換一行，行號不變，提示裡的「第 N 行」照樣對得上）
COMMENT_EN = {
    "# 每個大寫字母都被往後移了 key 格（Z 的下一個是 A），把它移回來就能解密。":
        "# Each uppercase letter was shifted forward by key (after Z comes A). Shift it back to decrypt.",
    "# 密碼被鏡像寫反了：把輸入的字串整個倒過來印出。":
        "# The password was written mirrored: print the input string reversed.",
    "# 校驗碼 = 所有數字的總和 % 100。第一行是 n，第二行是 n 個整數。":
        "# Checksum = sum of all numbers % 100. Line 1: n, line 2: n integers.",
    "# 檔名混進了雜訊：只保留「大寫英文字母」和「數字」，其他字元全部丟掉。":
        "# Noise got into the filename: keep only UPPERCASE letters and digits, drop everything else.",
    "# 時間戳記被往後調了 k 小時。輸入 h（0~23）和 k，輸出原本的時間（0~23）。":
        "# The timestamp was moved k hours forward. Given h (0~23) and k, print the original hour (0~23).",
}


def starter_code(problem):
    """這題的預設程式（英文模式下註解換成英文）。"""
    from scenes import settings
    code = problem["buggy_code"]
    if settings.is_en():
        code = "\n".join(COMMENT_EN.get(ln, ln) for ln in code.split("\n"))
    return code


JUDGE_TIMEOUT_S = 4.0         # 整份送出（10 筆測資）的總時限；超過就砍掉子行程、判 Time Limit Exceeded
SANDBOX = Path(__file__).with_name("oj_sandbox.py")

LABELS = {
    "CE": "Compile Error",
    "RE": "Runtime Error",
    "TLE": "Time Limit Exceeded",
}


def _same(out, expected):
    """忽略行尾空白、開頭與結尾的空行。"""
    a = [ln.rstrip() for ln in out.strip().splitlines()]
    b = [ln.rstrip() for ln in expected.strip().splitlines()]
    return a == b


def _verdict(raw, tests):
    """沙盒結果 → 判題結果。優先順序：CE > TLE > 全對 AC > 有執行錯誤 RE > 部分／全錯 NA。"""
    total = len(tests)
    if raw.get("ce"):
        return {"verdict": "CE", "passed": 0, "total": total, "label": LABELS["CE"]}
    if raw.get("tle"):
        return {"verdict": "TLE", "passed": 0, "total": total, "label": LABELS["TLE"]}
    results = raw.get("results") or []
    if raw.get("crash") or len(results) != total:
        return {"verdict": "RE", "passed": 0, "total": total, "label": LABELS["RE"]}
    if any(err == "TLE" for _, err in results):
        return {"verdict": "TLE", "passed": 0, "total": total, "label": LABELS["TLE"]}
    passed = sum(err is None and _same(out, exp) for (out, err), (_, exp) in zip(results, tests))
    if passed == total:
        return {"verdict": "AC", "passed": passed, "total": total, "label": f"All Accepted ({total}/{total})"}
    if any(err == "RE" for _, err in results):
        return {"verdict": "RE", "passed": passed, "total": total, "label": LABELS["RE"]}
    return {"verdict": "NA", "passed": passed, "total": total, "label": f"Not Accepted ({passed}/{total})"}


def _run_sandbox(code, inputs):
    """在獨立的 Python 子行程裡跑沙盒；開不了子行程時退回在本行程內跑（仍有行數上限）。"""
    payload = json.dumps({"code": code, "inputs": inputs}, ensure_ascii=False).encode("utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # Windows：不要跳出黑色主控台視窗
    try:
        proc = subprocess.run([sys.executable, "-I", str(SANDBOX)], input=payload, capture_output=True,
                              timeout=JUDGE_TIMEOUT_S, creationflags=flags)
    except subprocess.TimeoutExpired:
        return {"tle": True}
    except OSError as e:
        print(f"[oj_judge] 無法開判題子行程，改在遊戲內執行：{e}")
        from scenes import oj_sandbox
        return oj_sandbox.run_tests(code, inputs)
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except ValueError:                  # 子行程自己掛了（例如記憶體不足）
        return {"crash": True}


class Job:
    """背景判題：送出後馬上回來，遊戲照常畫面更新；done() 為 True 後用 result 拿結果。"""

    def __init__(self, code, problem):
        self.result = None
        tests = problem["tests"]
        self._thread = threading.Thread(
            target=lambda: setattr(self, "result", _verdict(_run_sandbox(code, [t[0] for t in tests]), tests)),
            daemon=True)
        self._thread.start()

    def done(self):
        return self.result is not None

    def wait(self):
        self._thread.join()
        return self.result


def judge(code, problem):
    """同步判題（測試、check_solution 用）。verdict：AC / NA / CE / RE / TLE。"""
    return Job(code, problem).wait()


def _finish(p):
    code = p["buggy_code"]
    for old, new in p.pop("fixes"):
        assert code.count(old) == 1, (p["problem_id"], old)
        code = code.replace(old, new)
    p["solution_code"] = code
    p["check_solution"] = lambda c, p=p: judge(c, p)["verdict"] == "AC"


for _p in PROBLEMS:
    _finish(_p)
