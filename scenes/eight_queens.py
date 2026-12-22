"""找教室的題組產生器（純邏輯，不含繪圖）：三間 8x8 教室各有 7 人入座，只有一間還有符合八皇后規則的空位。

用法：
    from scenes.eight_queens import generate_rooms
    rooms = generate_rooms()         # 依門的位置由左至右，順序已洗牌
    rooms[0]["taken"]                # 7 個已入座的 (row, col)，彼此同行、同列、對角線都不衝突
    rooms[0]["correct"]              # 唯一合法的空位 (row, col)；干擾教室沒有合法空位，為 None
row / col 皆從 1 起算。

干擾教室不能用「完整解拿掉一人」產生，因為被拿掉的那格一定還是合法座位；
所以這裡列舉所有「7 人互不衝突」的盤面，再依有沒有合法空位分成兩類。
"""
import random

N = 8
_boards = None                # (有合法空位的盤面, 沒有合法空位的盤面)，第一次使用時算好


def conflicts(a, b):
    """兩個座位是否同行、同列或同對角線。"""
    return a[0] == b[0] or a[1] == b[1] or abs(a[0] - b[0]) == abs(a[1] - b[1])


def all_boards():
    """用回溯法列舉所有 7 人互不衝突的盤面（恰好空一排），回傳 (有合法空位, 沒有合法空位) 兩個 list。
    每個盤面是 (已入座, 合法空位或 None)。7 人佔掉 7 排 7 行，所以合法空位最多只有一個，且一定在空的那一排。"""
    global _boards
    if _boards is None:
        solvable, dead = [], []

        def free_in(row, taken):
            return [(row, c) for c in range(1, N + 1)
                    if not any(conflicts((row, c), t) for t in taken)]

        def place(row, taken, skipped):        # skipped：空下來的那一排，還沒空過為 None
            if row > N:
                if skipped:
                    seats = free_in(skipped, taken)
                    (solvable if seats else dead).append((taken, seats[0] if seats else None))
                return
            if not skipped:
                place(row + 1, taken, row)
            for seat in free_in(row, taken):
                place(row + 1, taken | {seat}, skipped)

        place(1, frozenset(), None)
        _boards = solvable, dead
    return _boards


def generate_rooms():
    """產生三間教室（一間正確、兩間不同的干擾）並隨機洗牌。"""
    solvable, dead = all_boards()
    rooms = [{"taken": taken, "correct": seat}
             for taken, seat in [random.choice(solvable), *random.sample(dead, 2)]]
    random.shuffle(rooms)
    return rooms


def conflict_kind(a, b):
    """a、b 衝突的類型：'row'（同一排）、'col'（同一直行）、'diag'（對角線）；不衝突回傳 None。"""
    if a[0] == b[0]:
        return "row"
    if a[1] == b[1]:
        return "col"
    if abs(a[0] - b[0]) == abs(a[1] - b[1]):
        return "diag"
    return None


def nearest_conflict(seat, taken):
    """跟 seat 衝突的已入座者中離它最近的一位，回傳 (座位, 類型)；沒有衝突回傳 None。"""
    hits = [(t, conflict_kind(seat, t)) for t in taken if conflict_kind(seat, t)]
    if not hits:
        return None
    return min(hits, key=lambda h: (max(abs(h[0][0] - seat[0]), abs(h[0][1] - seat[1])), h[0]))
