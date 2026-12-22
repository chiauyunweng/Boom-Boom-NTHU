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

判題是真的把玩家的程式拿來跑，所以任何正確寫法都會過；比對輸出時忽略行尾空白與結尾空行。

用法：
    from scenes import oj_judge
    p = random.choice(oj_judge.PROBLEMS)
    oj_judge.judge(code, p)   # {"verdict": "AC", "passed": 10, "total": 10, "label": "All Accepted (10/10)"}
    p["check_solution"](code) # True / False
"""
import io
import random
import sys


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
            "先看題目註解：字母要「移回來」。再檢查有沒有少打符號、運算子的方向對不對！",
            "去看看第 6、7 行：第 6 行結尾是不是少了什麼？第 7 行是往前還是往後移？",
            "來不及了！第 6 行結尾補上冒號「:」，第 7 行的「+ key」改成「- key」再按 Submit！",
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
            "倒著印字串時，迴圈要從哪裡開始、在哪裡結束？檢查一下迴圈的範圍！",
            "去看第 5 行的 range：印出來是不是每次都少了第一個字？",
            "來不及了！把第 5 行的「range(len(s) - 1, 0, -1)」改成「range(len(s) - 1, -1, -1)」再按 Submit！",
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
            "總和要從多少開始加？每個數字都有加到嗎？檢查初始值和迴圈範圍！",
            "去看第 5 行的初始值，還有第 6 行的 range 是不是少算了最後一個數字？",
            "來不及了！第 5 行改成「total = 0」，第 6 行改成「range(len(a))」再按 Submit！",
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
            "題目要留下大寫字母「或」數字：檢查判斷條件用的函式，還有 and / or 有沒有寫反！",
            "第 6 行的 if 怪怪的：一個字元有可能同時是小寫又是數字嗎？要留的是小寫還是大寫？",
            "來不及了！把第 6 行改成「if ch.isupper() or ch.isdigit():」再按 Submit！",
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
            "要「往回」調時間，而且答案要落在 0~23：檢查運算子，還有超過一天時怎麼繞回來！",
            "去看第 5 行：應該是加還是減？是不是少了讓答案回到 0~23 的那一步？",
            "來不及了！把第 5 行改成「original = (h - k) % 24」再按 Submit！",
        ],
        "tests": _clock_tests(),
    },
]

STEP_LIMIT = 200_000          # 執行超過這麼多行就判 Time Limit Exceeded（防無窮迴圈卡住遊戲）

LABELS = {
    "CE": "Compile Error",
    "RE": "Runtime Error",
    "TLE": "Time Limit Exceeded",
}


class _StepLimit(BaseException):
    """繼承 BaseException：玩家程式裡的 `except Exception` 攔不到。"""


def _run_one(compiled, stdin_text):
    """跑一筆測資，回傳 (輸出, 例外或 None)。"""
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
    sys.stdin, sys.stdout = io.StringIO(stdin_text), io.StringIO()
    error = None
    try:
        sys.settrace(global_trace)
        exec(compiled, {"__name__": "__main__"})
    except _StepLimit:
        error = "TLE"
    except SystemExit:
        pass
    except Exception as e:          # noqa: BLE001 — 玩家程式的任何錯誤都算 Runtime Error
        error = e
    finally:
        sys.settrace(old_trace)
        out = sys.stdout.getvalue()
        sys.stdin, sys.stdout = old_in, old_out
    return out, error


def _same(out, expected):
    """忽略行尾空白與結尾空行。"""
    a = [ln.rstrip() for ln in out.rstrip().splitlines()]
    b = [ln.rstrip() for ln in expected.rstrip().splitlines()]
    return a == b


def judge(code, problem):
    """判題。verdict：AC / NA（部分或全錯）/ CE / RE（全錯且都是執行錯誤）/ TLE。"""
    tests = problem["tests"]
    total = len(tests)
    try:
        compiled = compile(code, "<submission>", "exec")
    except (SyntaxError, ValueError):
        return {"verdict": "CE", "passed": 0, "total": total, "label": LABELS["CE"]}
    passed, errors = 0, 0
    for stdin_text, expected in tests:
        out, error = _run_one(compiled, stdin_text)
        if error == "TLE":
            return {"verdict": "TLE", "passed": passed, "total": total, "label": LABELS["TLE"]}
        if error is not None:
            errors += 1
        elif _same(out, expected):
            passed += 1
    if passed == total:
        return {"verdict": "AC", "passed": passed, "total": total, "label": f"All Accepted ({total}/{total})"}
    if passed == 0 and errors == total:
        return {"verdict": "RE", "passed": 0, "total": total, "label": LABELS["RE"]}
    return {"verdict": "NA", "passed": passed, "total": total, "label": f"Not Accepted ({passed}/{total})"}


def _finish(p):
    code = p["buggy_code"]
    for old, new in p.pop("fixes"):
        assert code.count(old) == 1, (p["problem_id"], old)
        code = code.replace(old, new)
    p["solution_code"] = code
    p["check_solution"] = lambda c, p=p: judge(c, p)["verdict"] == "AC"


for _p in PROBLEMS:
    _finish(_p)
