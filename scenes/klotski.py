"""華容道棋盤規則（純邏輯，不含繪圖）：4 欄 x 5 列、底部中央 2 格寬的出口。

用法：
    from scenes.klotski import Board
    board = Board()                  # 使用 LAYOUT 的初始盤面
    board.can_move(i, (0, 1))        # 第 i 塊能不能往下移一格
    board.move(i, (0, 1))            # 移動；目標方塊從出口推出去後 board.escaped 為 True
"""

COLS, ROWS = 4, 5
EXIT_COL = 1                  # 出口左邊那一欄（出口寬 2 格：第 1、2 欄）
DIRS = [(0, 1), (0, -1), (-1, 0), (1, 0)]      # 下、上、左、右

# 初始盤面：經典佈局「捷足先登」，確定有解（最少 32 步，比 81 步的「橫刀立馬」適合 3 分鐘限時）。
# 每個字母是一塊方塊，「.」是空格；T 是要推出去的 2x2 目標。
# 換佈局只要改這裡，但請先確認有解。例如「橫刀立馬」：
#   "aTTb" / "aTTb" / "chhd" / "cwxd" / "y..z"
LAYOUT = (
    "wTTx",
    "yTTz",
    ".hh.",
    "abcd",
    "abcd",
)
TARGET = "T"


class Block:
    def __init__(self, key, col, row, w, h):
        self.key, self.col, self.row, self.w, self.h = key, col, row, w, h

    def cells(self):
        return {(self.col + x, self.row + y) for x in range(self.w) for y in range(self.h)}


class Board:
    def __init__(self, layout=LAYOUT):
        cells = {}
        for r, line in enumerate(layout):
            for c, key in enumerate(line):
                if key != ".":
                    cells.setdefault(key, []).append((c, r))
        self.blocks = []
        for key, pts in cells.items():
            cs, rs = [p[0] for p in pts], [p[1] for p in pts]
            self.blocks.append(Block(key, min(cs), min(rs),
                                     max(cs) - min(cs) + 1, max(rs) - min(rs) + 1))
        self.escaped = False

    def _at_exit(self, b):
        return b.key == TARGET and b.col == EXIT_COL and b.row + b.h == ROWS

    def can_move(self, i, d):
        """第 i 塊能否往 d 移動一格（目標方塊在出口上方時，可以往下推出棋盤）。"""
        b = self.blocks[i]
        if self.escaped:
            return False
        if d == (0, 1) and self._at_exit(b):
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
        if d == (0, 1) and self._at_exit(b):
            self.escaped = True
        else:
            b.col += d[0]
            b.row += d[1]
        return True
