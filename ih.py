import time
import random

# Precompute 3x3 bitmask lookup tables (512 possible states per 3x3 board)
WIN_MASKS = [
    0b000000111, 0b000111000, 0b111000000,  # Rows
    0b001001001, 0b010010010, 0b100100100,  # Cols
    0b100010001, 0b001010100               # Diags
]

IS_WIN = [False] * 512
POS_SCORE = [0] * 512
CELL_WEIGHTS = [3, 2, 3, 2, 4, 2, 3, 2, 3]

for mask in range(512):
    for w in WIN_MASKS:
        if (mask & w) == w:
            IS_WIN[mask] = True
            break
    for i in range(9):
        if mask & (1 << i):
            POS_SCORE[mask] += CELL_WEIGHTS[i]

# Zobrist hashing table for Transposition Table
random.seed(42)
ZOBRIST_CELL = [[[random.getrandbits(64) for _ in range(9)] for _ in range(9)] for _ in range(2)]
ZOBRIST_ACTIVE = [random.getrandbits(64) for _ in range(10)]
ZOBRIST_TURN = random.getrandbits(64)

INF = 10_000_000
WIN_VAL = 1_000_000


class UltimateBitboardBot:
    def __init__(self):
        self.p0 = [0] * 9
        self.p1 = [0] * 9
        self.macro0 = 0
        self.macro1 = 0
        self.macro_full = 0
        self.active = 9
        self.turn = 0
        self.zobrist = 0
        self.tt = {}
        self.killers = [[None, None] for _ in range(64)]

    def get_moves(self):
        moves = []
        if self.active < 9 and not (self.macro_full & (1 << self.active)):
            boards = (self.active,)
        else:
            boards = [b for b in range(9) if not (self.macro_full & (1 << b))]

        for b in boards:
            occ = self.p0[b] | self.p1[b]
            empty = (~occ) & 0x1FF
            while empty:
                lsb = empty & -empty
                c = lsb.bit_length() - 1
                moves.append((b, c))
                empty ^= lsb
        return moves

    def make_move(self, b, c):
        bit = 1 << c
        b_bit = 1 << b
        prev_state = (
            self.p0[b], self.p1[b],
            self.macro0, self.macro1, self.macro_full,
            self.active, self.zobrist
        )

        self.zobrist ^= ZOBRIST_CELL[self.turn][b][c]
        self.zobrist ^= ZOBRIST_ACTIVE[self.active]

        if self.turn == 0:
            self.p0[b] |= bit
            if IS_WIN[self.p0[b]]:
                self.macro0 |= b_bit
                self.macro_full |= b_bit
            elif (self.p0[b] | self.p1[b]) == 0x1FF:
                self.macro_full |= b_bit
        else:
            self.p1[b] |= bit
            if IS_WIN[self.p1[b]]:
                self.macro1 |= b_bit
                self.macro_full |= b_bit
            elif (self.p0[b] | self.p1[b]) == 0x1FF:
                self.macro_full |= b_bit

        self.active = c if not (self.macro_full & (1 << c)) else 9
        self.zobrist ^= ZOBRIST_ACTIVE[self.active]
        self.zobrist ^= ZOBRIST_TURN
        self.turn ^= 1
        return prev_state

    def unmake_move(self, b, c, prev_state):
        self.turn ^= 1
        (
            self.p0[b], self.p1[b],
            self.macro0, self.macro1, self.macro_full,
            self.active, self.zobrist
        ) = prev_state

    def evaluate(self):
        my_macro = self.macro0 if self.turn == 0 else self.macro1
        op_macro = self.macro1 if self.turn == 0 else self.macro0
        my_boards = self.p0 if self.turn == 0 else self.p1
        op_boards = self.p1 if self.turn == 0 else self.p0

        if IS_WIN[my_macro]:
            return WIN_VAL
        if IS_WIN[op_macro]:
            return -WIN_VAL
        if self.macro_full == 0x1FF:
            return 0

        score = (POS_SCORE[my_macro] - POS_SCORE[op_macro]) * 180

        for w in WIN_MASKS:
            if (my_macro & w) and not (op_macro & w):
                if bin(my_macro & w).count('1') == 2:
                    score += 350
            elif (op_macro & w) and not (my_macro & w):
                if bin(op_macro & w).count('1') == 2:
                    score -= 350

        open_boards = (~self.macro_full) & 0x1FF
        while open_boards:
            lsb = open_boards & -open_boards
            b = lsb.bit_length() - 1
            mb = my_boards[b]
            ob = op_boards[b]
            w_mult = CELL_WEIGHTS[b]

            score += (POS_SCORE[mb] - POS_SCORE[ob]) * 4 * w_mult

            for w in WIN_MASKS:
                if (mb & w) and not (ob & w) and bin(mb & w).count('1') == 2:
                    score += 22 * w_mult
                elif (ob & w) and not (mb & w) and bin(ob & w).count('1') == 2:
                    score -= 22 * w_mult

            open_boards ^= lsb

        if self.active == 9:
            score += 110

        return score

    def order_moves(self, moves, tt_move, ply):
        my_boards = self.p0 if self.turn == 0 else self.p1
        op_boards = self.p1 if self.turn == 0 else self.p0
        k1, k2 = self.killers[ply]

        def score_move(m):
            if m == tt_move:
                return 100000
            b, c = m
            s = 0
            bit = 1 << c
            if IS_WIN[my_boards[b] | bit]:
                s += 5000
            if IS_WIN[op_boards[b] | bit]:
                s += 3000
            if self.macro_full & (1 << c):
                s -= 1500
            if m == k1:
                s += 1000
            elif m == k2:
                s += 900
            s += CELL_WEIGHTS[c] * 10
            return s

        moves.sort(key=score_move, reverse=True)
        return moves
    def negamax(self, depth, alpha, beta, ply, stop_time):
        if (self.nodes & 2047) == 0 and time.perf_counter() >= stop_time:
            self.timeout = True
            return 0
        self.nodes += 1

        if IS_WIN[self.macro0]:
            return (WIN_VAL - ply) if self.turn == 0 else -(WIN_VAL - ply)
        if IS_WIN[self.macro1]:
            return (WIN_VAL - ply) if self.turn == 1 else -(WIN_VAL - ply)
        if self.macro_full == 0x1FF:
            return 0

        alpha_orig = alpha
        tt_entry = self.tt.get(self.zobrist)
        tt_move = None
        if tt_entry is not None:
            tt_depth, tt_flag, tt_val, tt_move = tt_entry
            if tt_depth >= depth:
                if tt_flag == 0:
                    return tt_val
                elif tt_flag == 1:
                    alpha = max(alpha, tt_val)
                elif tt_flag == 2:
                    beta = min(beta, tt_val)
                if alpha >= beta:
                    return tt_val

        if depth <= 0:
            return self.evaluate()

        moves = self.get_moves()
        if not moves:
            return 0

        moves = self.order_moves(moves, tt_move, ply)
        best_val = -INF
        best_move = moves[0]

        for idx, move in enumerate(moves):
            state = self.make_move(*move)
            if idx == 0:
                val = -self.negamax(depth - 1, -beta, -alpha, ply + 1, stop_time)
            else:
                val = -self.negamax(depth - 1, -alpha - 1, -alpha, ply + 1, stop_time)
                if alpha < val < beta and not self.timeout:
                    val = -self.negamax(depth - 1, -beta, -alpha, ply + 1, stop_time)
            self.unmake_move(*move, state)

            if self.timeout:
                return 0

            if val > best_val:
                best_val = val
                best_move = move
            if val > alpha:
                alpha = val
            if alpha >= beta:
                if move != self.killers[ply][0]:
                    self.killers[ply][1] = self.killers[ply][0]
                    self.killers[ply][0] = move
                break

        if len(self.tt) > 1_500_000:
            self.tt.clear()
        flag = 0 if alpha_orig < best_val < beta else (1 if best_val >= beta else 2)
        self.tt[self.zobrist] = (depth, flag, best_val, best_move)

        return best_val

    def find_best_move(self, time_limit=2.0):
        self.nodes = 0
        self.timeout = False
        stop_time = time.perf_counter() + time_limit
        moves = self.get_moves()
        if len(moves) == 1:
            return moves[0], 1, 1

        best_move = moves[0]
        completed_depth = 0

        for depth in range(1, 64):
            val = self.negamax(depth, -INF, INF, 0, stop_time)
            if self.timeout:
                break
            entry = self.tt.get(self.zobrist)
            if entry and entry[3] is not None:
                best_move = entry[3]
            completed_depth = depth
            if abs(val) >= WIN_VAL - 100:
                break

        return best_move, completed_depth, self.nodes

    def print_board(self):
        print("\n" + "=" * 25)
        for big_r in range(3):
            for small_r in range(3):
                row = []
                for big_c in range(3):
                    b = big_r * 3 + big_c
                    cells = []
                    for small_c in range(3):
                        bit = 1 << (small_r * 3 + small_c)
                        if self.p0[b] & bit:
                            cells.append('X')
                        elif self.p1[b] & bit:
                            cells.append('O')
                        else:
                            cells.append('.')
                    row.append(" ".join(cells))
                print(" | ".join(row))
            if big_r < 2:
                print("-" * 25)
        print("=" * 25)


def play():
    game = UltimateBitboardBot()
    ai_turn = 1         # 0 = AI plays X (first), 1 = AI plays O (second)
    think_time = 2.0    # Seconds per move

    print("You are X, Engine is O. Enter 'board cell' (0-8 each).")
    while not IS_WIN[game.macro0] and not IS_WIN[game.macro1] and game.macro_full != 0x1FF:
        game.print_board()
        valid = game.get_moves()

        if game.turn != ai_turn:
            print(f"Active board: {game.active if game.active < 9 else 'ANY'}")
            while True:
                try:
                    b, c = map(int, input("Your move (board cell): ").split())
                    if (b, c) in valid:
                        game.make_move(b, c)
                        break
                    print("Invalid move.")
                except ValueError:
                    print("Enter two integers 0-8 separated by space.")
        else:
            move, depth, nodes = game.find_best_move(think_time)
            print(f"Engine plays board {move[0]}, cell {move[1]} (depth {depth}, {nodes:,} nodes)")
            game.make_move(*move)

    game.print_board()
    if IS_WIN[game.macro0]:
        print("X wins!")
    elif IS_WIN[game.macro1]:
        print("O wins!")
    else:
        print("Draw!")


if __name__ == "__main__":
    play()
