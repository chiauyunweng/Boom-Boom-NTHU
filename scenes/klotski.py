"""化學館第二階段的滑塊解謎規則與求解器（純邏輯，不含繪圖）：6x6 正方形棋盤（Unblock Me 風格）。

規則：
    - 橫的方塊（2x1、3x1）只能左右滑，直的方塊（1x2、1x3）只能上下滑，一次移動一格。
    - 目標「氫化鋁鋰」是第 EXIT_ROW 列（第 3 列）的 2x1 橫方塊，把它往右推出右側出口就過關。

用法：
    from scenes.klotski import Board, Solver, pick_level
    index, level = pick_level()      # 從 LEVELS 隨機抽一組（不會跟上一次抽到的相同）
    board = Board(level["rows"])
    board.can_move(i, (1, 0))        # 第 i 塊能不能往右移一格
    board.move(i, (1, 0))            # 移動；目標從右側出口推出去後 board.escaped 為 True

    solver = Solver.for_board(board) # 這組盤面每個狀態離出口幾步（BFS；同一組盤面只算一次）
    solver.step(budget_ms=3)         # 每幀算一點，不卡畫面；solver.done 為 True 就算完了
    solver.next_move(board)          # 目前盤面的最佳下一步：(第幾塊, 方向)；還沒算完回傳 None

驗證題庫（每組都有解、照提示走一定推得出去、連抽 5 次不重複上一組）：
    uv run python -m scenes.klotski
"""
import random
import time
from collections import deque

COLS, ROWS = 6, 6
EXIT_ROW = 2                  # 出口在右側第 3 列（0 起算是 2）
TARGET = "T"
DIRS = [(0, 1), (0, -1), (-1, 0), (1, 0)]      # 下、上、左、右

# 盤面題庫：每次進關隨機抽一組。rows 是 6 個字串，每個字母是一塊方塊（同一個字母的格子組成一塊），
# 「.」是空格；T 是目標（第 3 列的 2x1 橫方塊）。方塊是橫是直看形狀，不看字母。
# 每組至少有 2 塊橫的、2 塊直的障礙物，物品欄的 5 種物品才都用得到。
# min_moves 是「一次移動一格」的最少步數（含最後推出出口那一步），用 BFS 算過；
# 新增或修改盤面後請跑 python -m scenes.klotski 驗證。
LEVELS = [
    {"name": "A", "min_moves": 44, "rows": ("fff...", "ddsoqp", "TTsoqp", "r.ee.p", "rbb.aa", "..cc..")},
    {"name": "B", "min_moves": 40, "rows": ("..ccp.", ".bbbp.", "oTT.q.", "o...q.", ".rsaat", ".rs..t")},
    {"name": "C", "min_moves": 39, "rows": ("bbb..o", "dd.qso", ".TTqso", "ccc.s.", "..praa", "..pr..")},
    {"name": "D", "min_moves": 37, "rows": ("cco.r.", "..oqr.", "TTtqr.", ".ptbbs", ".pdd.s", ".aa.ee")},
    {"name": "E", "min_moves": 33, "rows": ("t...ps", "tbb.ps", "TT.qps", "r.oqdd", "r.oqcc", "...aa.")},
    {"name": "F", "min_moves": 33, "rows": ("..ddbb", "aa.pq.", "rTTpq.", "rcccqo", "..seeo", "..s..o")},
    {"name": "G", "min_moves": 31, "rows": ("...aa.", "..ordd", "TTor.s", ".qobbs", "pqccct", "p....t")},
    {"name": "H", "min_moves": 29, "rows": ("o.saaa", "o.st..", "rTTtq.", "rbbbqp", "..ee.p", "ddcccp")},
    {"name": "I", "min_moves": 28, "rows": ("..ddu.", "tbb.ur", "tTTour", "ccpo.r", "qspaa.", "qs.eee")},
    {"name": "J", "min_moves": 26, "rows": ("q..cc.", "q.bb..", "qTT.o.", "aaa.op", "..r.op", "..rddp")},
]

last_level_index = None       # 上一次抽到第幾組（連續兩次不會抽到同一組）


def pick_level():
    """隨機抽一組盤面，回傳 (索引, 盤面 dict)。每次進關都要重新呼叫。"""
    global last_level_index
    choices = [i for i in range(len(LEVELS)) if i != last_level_index] or [0]
    last_level_index = random.choice(choices)
    return last_level_index, LEVELS[last_level_index]


class Block:
    def __init__(self, key, col, row, w, h):
        self.key, self.col, self.row, self.w, self.h = key, col, row, w, h

    @property
    def horizontal(self):
        return self.w > self.h

    def cells(self):
        return {(self.col + x, self.row + y) for x in range(self.w) for y in range(self.h)}


class Board:
    def __init__(self, rows):
        cells = {}
        for r, line in enumerate(rows):
            for c, key in enumerate(line):
                if key != ".":
                    cells.setdefault(key, []).append((c, r))
        self.blocks = []
        for key, pts in cells.items():
            cs, rs = [p[0] for p in pts], [p[1] for p in pts]
            self.blocks.append(Block(key, min(cs), min(rs),
                                     max(cs) - min(cs) + 1, max(rs) - min(rs) + 1))
        self.blocks.sort(key=lambda b: b.key != TARGET)        # 目標固定是第 0 塊
        self.escaped = False

    def _at_exit(self, b):
        return b.key == TARGET and b.row == EXIT_ROW and b.col + b.w == COLS

    def can_move(self, i, d):
        """第 i 塊能否往 d 移動一格（只能沿自己的方向；目標在出口前時可以往右推出棋盤）。"""
        b = self.blocks[i]
        if self.escaped or (d[1] != 0 if b.horizontal else d[0] != 0):
            return False
        if d == (1, 0) and self._at_exit(b):
            return True
        dest = {(c + d[0], r + d[1]) for c, r in b.cells()}
        if any(not (0 <= c < COLS and 0 <= r < ROWS) for c, r in dest):
            return False
        return all(not (dest & o.cells()) for k, o in enumerate(self.blocks) if k != i)

    def move(self, i, d):
        """移動一格；不合法就不動並回傳 False。"""
        if not self.can_move(i, d):
            return False
        b = self.blocks[i]
        if d == (1, 0) and self._at_exit(b):
            self.escaped = True
        else:
            b.col += d[0]
            b.row += d[1]
        return True


# ---------------- 求解器 ----------------
# 每塊只能沿一個方向動，所以狀態就是「每塊在自己那條線上的位置」：橫的記欄、直的記列。
def _state(board):
    return tuple(b.col if b.horizontal else b.row for b in board.blocks)


class Solver:
    """對一組盤面算出「每個走得到的狀態離出口還有幾步」。

    先從初始盤面 BFS 找出所有走得到的狀態，再從所有「目標在出口前」的狀態倒著 BFS 算距離。
    移動都可以反向，所以玩家不管怎麼推，目前盤面一定在表裡，查表就知道最佳下一步。
    step(budget_ms) 每次只算一點點，給遊戲迴圈每幀呼叫，畫面不會卡。
    """

    _cache = {}

    @classmethod
    def for_board(cls, board):
        """同一組盤面（初始狀態相同）共用一個 Solver，重玩、Reset 都不用重算。"""
        key = tuple((b.key, b.col, b.row, b.w, b.h) for b in board.blocks)
        if key not in cls._cache:
            cls._cache[key] = cls(board)
        return cls._cache[key]

    def __init__(self, board):
        # 每塊的 (長度, 是否橫, 固定的那個座標)，以及位置 p 時佔的格子遮罩
        self._lines = [(b.w if b.horizontal else b.h, b.horizontal, b.row if b.horizontal else b.col)
                       for b in board.blocks]
        self._masks = []
        for length, horiz, fixed in self._lines:
            ms = []
            for p in range((COLS if horiz else ROWS) - length + 1):
                m = 0
                for k in range(length):
                    x, y = (p + k, fixed) if horiz else (fixed, p + k)
                    m |= 1 << (y * COLS + x)
                ms.append(m)
            self._masks.append(ms)
        self._goal_pos = COLS - self._lines[0][0]              # 目標方塊在出口前的欄
        start = _state(board)
        self._seen = {start}
        self._queue = deque([start])
        self._goals = []
        self.dist = {}
        self._phase = 1
        self.done = False

    def _neighbors(self, state):
        masks = [self._masks[i][p] for i, p in enumerate(state)]
        occ = 0
        for m in masks:
            occ |= m
        for i, p in enumerate(state):
            rest = occ & ~masks[i]
            line = self._masks[i]
            for q in (p - 1, p + 1):
                if 0 <= q < len(line) and not line[q] & rest:
                    nxt = list(state)
                    nxt[i] = q
                    yield tuple(nxt)

    def step(self, budget_ms=3.0):
        end = time.perf_counter() + budget_ms / 1000
        while not self.done and time.perf_counter() < end:
            for _ in range(64):
                if not self._queue:
                    self._next_phase()
                    break
                cur = self._queue.popleft()
                if self._phase == 1:
                    if cur[0] == self._goal_pos:
                        self._goals.append(cur)
                    for n in self._neighbors(cur):
                        if n not in self._seen:
                            self._seen.add(n)
                            self._queue.append(n)
                else:
                    d = self.dist[cur] + 1
                    for n in self._neighbors(cur):
                        if n not in self.dist:
                            self.dist[n] = d
                            self._queue.append(n)
        return self.done

    def _next_phase(self):
        if self._phase == 1:
            self._phase = 2
            self.dist = {g: 0 for g in self._goals}
            self._queue = deque(self._goals)
            self._seen = None
        else:
            self.done = True

    def solve_now(self):
        while not self.step(1000):
            pass
        return self

    def steps_left(self, board):
        """目前盤面最少還要幾步（含推出出口那一步）；算完前或無解回傳 None。"""
        if not self.done:
            return None
        d = self.dist.get(_state(board))
        return None if d is None else d + 1

    def next_move(self, board):
        """最佳下一步 (方塊編號, 方向)；還沒算完、已經推出去或無解回傳 None。"""
        if not self.done or board.escaped:
            return None
        cur = self.dist.get(_state(board))
        if cur is None:
            return None
        if cur == 0:
            return 0, (1, 0)                                    # 目標在出口前：往右推出去
        for i, b in enumerate(board.blocks):
            for d in DIRS:
                if not board.can_move(i, d):
                    continue
                b.col += d[0]
                b.row += d[1]
                nd = self.dist.get(_state(board))
                b.col -= d[0]
                b.row -= d[1]
                if nd is not None and nd < cur:
                    return i, d
        return None


def _check_level(level):
    """驗證一組盤面：格式、物品形狀齊全、有解、最少步數與 min_moves 相符、照提示走推得出去。回傳 (最少步數, 狀態數)。"""
    rows = level["rows"]
    assert len(rows) == ROWS and all(len(r) == COLS for r in rows), level["name"]
    board = Board(rows)
    for b in board.blocks:
        assert min(b.w, b.h) == 1 and 2 <= max(b.w, b.h) <= 3, (level["name"], b.key)
        assert len(b.cells()) == sum(line.count(b.key) for line in rows), (level["name"], b.key)
    target = board.blocks[0]
    assert target.key == TARGET and (target.w, target.h) == (2, 1) and target.row == EXIT_ROW, level["name"]
    others = board.blocks[1:]
    assert sum(b.horizontal for b in others) >= 2 and sum(not b.horizontal for b in others) >= 2, level["name"]
    solver = Solver(board).solve_now()
    best = solver.steps_left(board)
    assert best == level["min_moves"], (level["name"], best, level["min_moves"])
    n = 0
    while not board.escaped:
        i, d = solver.next_move(board)
        assert board.move(i, d)
        n += 1
    assert n == best, (level["name"], n, best)
    return best, len(solver.dist)


if __name__ == "__main__":
    print("== 題庫驗證 ==")
    for i, level in enumerate(LEVELS):
        t = time.perf_counter()
        best, states = _check_level(level)
        print(f"  第 {i} 組（{level['name']}）最少 {best} 步，可走到的狀態 {states} 個，求解 {(time.perf_counter() - t) * 1000:.0f} ms")
    print("== 連續進關 5 次 ==")
    prev = None
    for k in range(5):
        index, level = pick_level()
        board = Board(level["rows"])
        first = board.blocks[1]
        print(f"  第 {k + 1} 次：level_index = {index}，目標 T 在 (欄 {board.blocks[0].col}, 列 {board.blocks[0].row})，"
              f"第一塊障礙物 {first.key} 在 (欄 {first.col}, 列 {first.row})")
        assert index != prev, "連續兩次抽到同一組"
        prev = index
    print("全部通過")
