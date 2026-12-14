import sys
import json
import math
import time
import random

# ==============================================================================
# 1. BITBOARD CONSTANTS & PRECOMPUTED LOOKUP TABLES
# ==============================================================================

WIN_MASKS = (
    0b000000111, 0b000111000, 0b111000000,  # Rows
    0b001001001, 0b010010010, 0b100100100,  # Cols
    0b100010001, 0b001010100               # Diags
)

CELL_WEIGHTS = (3, 2, 3, 2, 4, 2, 3, 2, 3)

IS_WIN = [False] * 512
POS_SCORE = [0] * 512
WIN_MOVES_MASK = [0] * 512
BOARD_EVAL = [[0] * 512 for _ in range(512)]
MACRO_EVAL = [[0] * 512 for _ in range(512)]
IS_DEAD = [[False] * 512 for _ in range(512)]
VALID_MOVES_LUT = [[] for _ in range(512)]

for mask in range(512):
    for w in WIN_MASKS:
        if (mask & w) == w:
            IS_WIN[mask] = True
            break
    for i in range(9):
        if mask & (1 << i):
            POS_SCORE[mask] += CELL_WEIGHTS[i]
        else:
            VALID_MOVES_LUT[mask].append(i)
            if IS_WIN[mask | (1 << i)]:
                WIN_MOVES_MASK[mask] |= (1 << i)

for m0 in range(512):
    for m1 in range(512):
        if m0 & m1:
            continue

        # Micro-board static evaluation
        score = (POS_SCORE[m0] - POS_SCORE[m1]) * 6
        can0 = False
        can1 = False
        threats0 = 0
        threats1 = 0

        for w in WIN_MASKS:
            h0 = (m0 & w) != 0
            h1 = (m1 & w) != 0
            if not h1:
                can0 = True
                c0 = bin(m0 & w).count("1")
                if c0 == 2:
                    score += 36
                    threats0 += 1
                elif c0 == 1:
                    score += 7
            if not h0:
                can1 = True
                c1 = bin(m1 & w).count("1")
                if c1 == 2:
                    score -= 36
                    threats1 += 1
                elif c1 == 1:
                    score -= 7

        # Bonus for micro-forks (2+ simultaneous winning threats)
        if threats0 >= 2:
            score += 45
        if threats1 >= 2:
            score -= 45

        BOARD_EVAL[m0][m1] = score
        if not can0 and not can1:
            IS_DEAD[m0][m1] = True

        # Macro-board static evaluation (heavily values big-board lines & forks)
        m_score = (POS_SCORE[m0] - POS_SCORE[m1]) * 160
        m_threats0 = 0
        m_threats1 = 0
        for w in WIN_MASKS:
            h0 = (m0 & w) != 0
            h1 = (m1 & w) != 0
            if not h1:
                c0 = bin(m0 & w).count("1")
                if c0 == 2:
                    m_score += 480
                    m_threats0 += 1
                elif c0 == 1:
                    m_score += 90
            if not h0:
                c1 = bin(m1 & w).count("1")
                if c1 == 2:
                    m_score -= 480
                    m_threats1 += 1
                elif c1 == 1:
                    m_score -= 90

        if m_threats0 >= 2:
            m_score += 900
        if m_threats1 >= 2:
            m_score -= 900

        MACRO_EVAL[m0][m1] = m_score

random.seed(20261214)
ZOBRIST_CELL = [[[random.getrandbits(64) for _ in range(9)] for _ in range(9)] for _ in range(2)]
ZOBRIST_ACTIVE = [random.getrandbits(64) for _ in range(10)]
ZOBRIST_TURN = random.getrandbits(64)

INF = 10_000_000
WIN_VAL = 1_000_000

# ==============================================================================
# 2. ULTRA-FAST BITBOARD GAME STATE
# ==============================================================================

class UltraState:
    __slots__ = (
        'p0', 'p1', 'macro0', 'macro1', 'macro_full',
        'active', 'turn', 'zobrist', 'ply'
    )

    def __init__(self):
        self.p0 = [0] * 9
        self.p1 = [0] * 9
        self.macro0 = 0
        self.macro1 = 0
        self.macro_full = 0
        self.active = 9
        self.turn = 0
        self.zobrist = 0
        self.ply = 0

    @classmethod
    def from_engine_json(cls, data):
        s = cls()
        board = data["board"]
        macro = data["macro_board"]
        forced = data["forced_location"]
        player = data["player"]  # 1 = X (turn 0), 2 = O (turn 1)

        s.turn = 0 if player == 1 else 1
        s.ply = data.get("turn_number", 1) - 1
        z = ZOBRIST_TURN if s.turn == 1 else 0

        for b in range(9):
            m0 = 0
            m1 = 0
            mini = board[b]
            for c in range(9):
                val = mini[c]
                if val == 1:
                    m0 |= (1 << c)
                    z ^= ZOBRIST_CELL[0][b][c]
                elif val == 2:
                    m1 |= (1 << c)
                    z ^= ZOBRIST_CELL[1][b][c]
            s.p0[b] = m0
            s.p1[b] = m1

            m_status = macro[b]
            if m_status == 1:
                s.macro0 |= (1 << b)
                s.macro_full |= (1 << b)
            elif m_status == 2:
                s.macro1 |= (1 << b)
                s.macro_full |= (1 << b)
            elif m_status == 3 or IS_DEAD[m0][m1]:
                s.macro_full |= (1 << b)

        if forced == -1 or (s.macro_full & (1 << forced)):
            s.active = 9
        else:
            s.active = forced

        z ^= ZOBRIST_ACTIVE[s.active]
        s.zobrist = z
        return s

    def clone(self):
        s = UltraState.__new__(UltraState)
        s.p0 = self.p0[:]
        s.p1 = self.p1[:]
        s.macro0 = self.macro0
        s.macro1 = self.macro1
        s.macro_full = self.macro_full
        s.active = self.active
        s.turn = self.turn
        s.zobrist = self.zobrist
        s.ply = self.ply
        return s

    def is_terminal(self):
        if IS_WIN[self.macro0]:
            return 1
        if IS_WIN[self.macro1]:
            return -1
        if self.macro_full == 0x1FF:
            return 0
        return None

    def get_moves(self, tactical_only=False):
        if self.active < 9 and not (self.macro_full & (1 << self.active)):
            boards = (self.active,)
        else:
            boards = []
            open_b = (~self.macro_full) & 0x1FF
            while open_b:
                lsb = open_b & -open_b
                boards.append(lsb.bit_length() - 1)
                open_b ^= lsb

        moves = []
        if not tactical_only:
            for b in boards:
                occ = self.p0[b] | self.p1[b]
                for c in VALID_MOVES_LUT[occ]:
                    moves.append((b, c))
            return moves

        my_b = self.p0 if self.turn == 0 else self.p1
        op_b = self.p1 if self.turn == 0 else self.p0
        for b in boards:
            occ = self.p0[b] | self.p1[b]
            for c in VALID_MOVES_LUT[occ]:
                bit = 1 << c
                if IS_WIN[my_b[b] | bit] or IS_WIN[op_b[b] | bit]:
                    moves.append((b, c))
        return moves

    def make_move(self, b, c):
        bit = 1 << c
        b_bit = 1 << b
        prev = (
            self.p0[b], self.p1[b],
            self.macro0, self.macro1, self.macro_full,
            self.active, self.zobrist, self.ply
        )

        self.zobrist ^= ZOBRIST_CELL[self.turn][b][c] ^ ZOBRIST_ACTIVE[self.active]

        if self.turn == 0:
            self.p0[b] |= bit
            if IS_WIN[self.p0[b]]:
                self.macro0 |= b_bit
                self.macro_full |= b_bit
            elif IS_DEAD[self.p0[b]][self.p1[b]]:
                self.macro_full |= b_bit
        else:
            self.p1[b] |= bit
            if IS_WIN[self.p1[b]]:
                self.macro1 |= b_bit
                self.macro_full |= b_bit
            elif IS_DEAD[self.p0[b]][self.p1[b]]:
                self.macro_full |= b_bit

        self.active = c if not (self.macro_full & (1 << c)) else 9
        self.zobrist ^= ZOBRIST_ACTIVE[self.active] ^ ZOBRIST_TURN
        self.turn ^= 1
        self.ply += 1
        return prev

    def unmake_move(self, b, c, prev):
        self.turn ^= 1
        (
            self.p0[b], self.p1[b],
            self.macro0, self.macro1, self.macro_full,
            self.active, self.zobrist, self.ply
        ) = prev

    def empty_cells_count(self):
        count = 0
        open_b = (~self.macro_full) & 0x1FF
        while open_b:
            lsb = open_b & -open_b
            b = lsb.bit_length() - 1
            occ = self.p0[b] | self.p1[b]
            count += 9 - bin(occ).count("1")
            open_b ^= lsb
        return count

    def evaluate_static(self):
        if IS_WIN[self.macro0]:
            return WIN_VAL if self.turn == 0 else -WIN_VAL
        if IS_WIN[self.macro1]:
            return WIN_VAL if self.turn == 1 else -WIN_VAL
        if self.macro_full == 0x1FF:
            return 0

        # 1. Exact Macro-board & Fork Evaluation
        score = MACRO_EVAL[self.macro0][self.macro1]

        # 2. Micro-board evaluation weighted by big-board square importance
        open_b = (~self.macro_full) & 0x1FF
        while open_b:
            lsb = open_b & -open_b
            b = lsb.bit_length() - 1
            score += BOARD_EVAL[self.p0[b]][self.p1[b]] * CELL_WEIGHTS[b]
            open_b ^= lsb

        rel = score if self.turn == 0 else -score

        # 3. Free-move bonus (stronger when macro threats exist)
        if self.active == 9:
            rel += 180

        return rel

# ==============================================================================
# 3. PERSISTENT PUCT MONTE CARLO TREE SEARCH
# ==============================================================================

class MCTSNode:
    __slots__ = ('parent', 'move', 'children', 'wins', 'visits', 'prior', 'untried', 'zobrist')

    def __init__(self, zobrist, parent=None, move=None, prior=0.0, untried=None):
        self.zobrist = zobrist
        self.parent = parent
        self.move = move
        self.children = {}  # move -> MCTSNode
        self.wins = 0.0
        self.visits = 0
        self.prior = prior
        self.untried = untried if untried is not None else []

    def uct_select(self, c_puct=1.35):
        sqrt_parent = math.sqrt(self.visits)
        best_score = -1e18
        best_child = None
        for child in self.children.values():
            q = (child.wins / child.visits) if child.visits > 0 else 0.0
            u = c_puct * child.prior * (sqrt_parent / (1 + child.visits))
            score = q + u
            if score > best_score:
                best_score = score
                best_child = child
        return best_child

class MCTSBrain:
    def __init__(self):
        self.cached_root = None

    def compute_priors(self, state, moves):
        my_b = state.p0 if state.turn == 0 else state.p1
        op_b = state.p1 if state.turn == 0 else state.p0
        my_macro = state.macro0 if state.turn == 0 else state.macro1
        op_macro = state.macro1 if state.turn == 0 else state.macro0
        weights = []
        total = 0.0

        for b, c in moves:
            w = float(CELL_WEIGHTS[c]) * 1.5
            bit = 1 << c
            b_bit = 1 << b

            # Immediate mini-board win
            if IS_WIN[my_b[b] | bit]:
                w += 55.0
                if IS_WIN[my_macro | b_bit]:
                    w += 2000.0

            # Immediate mini-board block
            if IS_WIN[op_b[b] | bit]:
                w += 38.0
                if IS_WIN[op_macro | b_bit]:
                    w += 800.0

            # Penalize sending opponent to a won/dead board (giving free choice)
            if state.macro_full & (1 << c):
                w *= 0.18
            # Penalize sending opponent to a board where they already have a winning move
            elif WIN_MOVES_MASK[op_b[c]] & (~(state.p0[c] | state.p1[c]) & 0x1FF):
                w *= 0.35

            weights.append(w)
            total += w

        if total <= 0:
            p = 1.0 / len(moves)
            return [p] * len(moves)
        return [w / total for w in weights]

    def fast_rollout(self, state):
        for _ in range(82):
            term = state.is_terminal()
            if term is not None:
                return term

            if state.active < 9 and not (state.macro_full & (1 << state.active)):
                b = state.active
            else:
                open_b = (~state.macro_full) & 0x1FF
                choices = []
                while open_b:
                    lsb = open_b & -open_b
                    choices.append(lsb.bit_length() - 1)
                    open_b ^= lsb
                b = random.choice(choices)

            occ = state.p0[b] | state.p1[b]
            my_mask = state.p0[b] if state.turn == 0 else state.p1[b]
            op_mask = state.p1[b] if state.turn == 0 else state.p0[b]
            empty = (~occ) & 0x1FF

            win_c = WIN_MOVES_MASK[my_mask] & empty
            if win_c:
                c = (win_c & -win_c).bit_length() - 1
            else:
                blk_c = WIN_MOVES_MASK[op_mask] & empty
                if blk_c:
                    c = (blk_c & -blk_c).bit_length() - 1
                else:
                    valid = VALID_MOVES_LUT[occ]
                    safe = [mv for mv in valid if not (state.macro_full & (1 << mv))]
                    c = random.choice(safe if safe else valid)

            state.make_move(b, c)

        ev = state.evaluate_static()
        if state.turn == 1:
            ev = -ev
        return math.tanh(ev / 650.0)

    def _find_reusable_root(self, root_state):
        if self.cached_root is None:
            return None
        if self.cached_root.zobrist == root_state.zobrist:
            return self.cached_root
        # Check grandchildren (our move -> opponent's reply)
        for child in self.cached_root.children.values():
            if child.zobrist == root_state.zobrist:
                return child
            for grandchild in child.children.values():
                if grandchild.zobrist == root_state.zobrist:
                    return grandchild
        return None

    def search(self, root_state, stop_time):
        moves = root_state.get_moves()
        if len(moves) == 1:
            return moves[0], 1

        root = self._find_reusable_root(root_state)
        reused = root is not None
        if root is None:
            priors = self.compute_priors(root_state, moves)
            root = MCTSNode(root_state.zobrist, untried=list(zip(moves, priors)))
        else:
            root.parent = None

        simulations = 0

        while time.perf_counter() < stop_time:
            node = root
            sim_state = root_state.clone()

            # 1. Selection
            while not node.untried and node.children:
                node = node.uct_select()
                sim_state.make_move(*node.move)

            # 2. Expansion
            if node.untried and sim_state.is_terminal() is None:
                move, prior = node.untried.pop()
                sim_state.make_move(*move)
                next_moves = sim_state.get_moves()
                next_priors = self.compute_priors(sim_state, next_moves) if next_moves else []
                child = MCTSNode(
                    zobrist=sim_state.zobrist,
                    parent=node,
                    move=move,
                    prior=prior,
                    untried=list(zip(next_moves, next_priors))
                )
                node.children[move] = child
                node = child

            # 3. Rollout
            outcome_x = self.fast_rollout(sim_state)

            # 4. Backpropagation
            curr_turn = sim_state.turn
            while node is not None:
                node.visits += 1
                mover_is_x = (curr_turn == 1)
                val = outcome_x if mover_is_x else -outcome_x
                node.wins += (val + 1.0) * 0.5
                curr_turn ^= 1
                node = node.parent

            simulations += 1

        if not root.children:
            return moves[0], simulations

        best_child = max(root.children.values(), key=lambda ch: ch.visits)
        self.cached_root = best_child
        tag = f"{simulations:,}+tree" if reused else f"{simulations:,}"
        return best_child.move, tag
# ==============================================================================
# 4. EXACT ALPHA-BETA + QUIESCENCE SOLVER
# ==============================================================================

class AlphaBetaSolver:
    def __init__(self):
        self.tt = {}
        self.killers = [[None, None] for _ in range(85)]
        self.history = [[[0] * 9 for _ in range(9)] for _ in range(2)]
        self.nodes = 0
        self.timeout = False

    def order_moves(self, state, moves, tt_move, ply):
        my_b = state.p0 if state.turn == 0 else state.p1
        op_b = state.p1 if state.turn == 0 else state.p0
        my_macro = state.macro0 if state.turn == 0 else state.macro1
        op_macro = state.macro1 if state.turn == 0 else state.macro0
        k1, k2 = self.killers[ply]
        hist = self.history[state.turn]

        def score(m):
            if m == tt_move:
                return 10_000_000
            b, c = m
            s = hist[b][c]
            bit = 1 << c
            b_bit = 1 << b

            if IS_WIN[my_b[b] | bit]:
                if IS_WIN[my_macro | b_bit]:
                    return 9_000_000
                s += 65_000
            if IS_WIN[op_b[b] | bit]:
                if IS_WIN[op_macro | b_bit]:
                    s += 80_000
                else:
                    s += 40_000
            if state.macro_full & (1 << c):
                s -= 22_000
            if m == k1:
                s += 15_000
            elif m == k2:
                s += 12_000
            s += CELL_WEIGHTS[c] * 100
            return s

        moves.sort(key=score, reverse=True)
        return moves

    def quiescence(self, state, alpha, beta, q_depth, stop_time):
        if (self.nodes & 2047) == 0 and time.perf_counter() >= stop_time:
            self.timeout = True
            return 0
        self.nodes += 1

        if IS_WIN[state.macro0]:
            return WIN_VAL if state.turn == 0 else -WIN_VAL
        if IS_WIN[state.macro1]:
            return WIN_VAL if state.turn == 1 else -WIN_VAL
        if state.macro_full == 0x1FF:
            return 0

        stand_pat = state.evaluate_static()
        if q_depth <= 0:
            return stand_pat

        if stand_pat >= beta:
            return beta
        if stand_pat > alpha:
            alpha = stand_pat

        tactical = state.get_moves(tactical_only=True)
        if not tactical:
            return stand_pat

        tactical = self.order_moves(state, tactical, None, 80)
        for move in tactical:
            prev = state.make_move(*move)
            val = -self.quiescence(state, -beta, -alpha, q_depth - 1, stop_time)
            state.unmake_move(*move, prev)

            if self.timeout:
                return 0
            if val >= beta:
                return beta
            if val > alpha:
                alpha = val

        return alpha

    def negamax(self, state, depth, alpha, beta, ply, stop_time):
        if (self.nodes & 2047) == 0 and time.perf_counter() >= stop_time:
            self.timeout = True
            return 0
        self.nodes += 1

        if IS_WIN[state.macro0]:
            return (WIN_VAL - ply) if state.turn == 0 else -(WIN_VAL - ply)
        if IS_WIN[state.macro1]:
            return (WIN_VAL - ply) if state.turn == 1 else -(WIN_VAL - ply)
        if state.macro_full == 0x1FF:
            return 0

        alpha_orig = alpha
        entry = self.tt.get(state.zobrist)
        tt_move = None
        if entry is not None:
            t_depth, t_flag, t_val, tt_move = entry
            if t_depth >= depth and ply > 0:
                if t_flag == 0:
                    return t_val
                elif t_flag == 1:
                    alpha = max(alpha, t_val)
                elif t_flag == 2:
                    beta = min(beta, t_val)
                if alpha >= beta:
                    return t_val

        if depth <= 0:
            return self.quiescence(state, alpha, beta, 2, stop_time)

        moves = state.get_moves()
        if not moves:
            return 0

        moves = self.order_moves(state, moves, tt_move, ply)
        best_val = -INF
        best_move = moves[0]

        for idx, move in enumerate(moves):
            prev = state.make_move(*move)

            # Late Move Reduction (LMR) for quiet late moves
            if idx >= 4 and depth >= 3 and state.active < 9:
                val = -self.negamax(state, depth - 2, -alpha - 1, -alpha, ply + 1, stop_time)
                if val > alpha and not self.timeout:
                    val = -self.negamax(state, depth - 1, -beta, -alpha, ply + 1, stop_time)
            elif idx == 0:
                val = -self.negamax(state, depth - 1, -beta, -alpha, ply + 1, stop_time)
            else:
                val = -self.negamax(state, depth - 1, -alpha - 1, -alpha, ply + 1, stop_time)
                if alpha < val < beta and not self.timeout:
                    val = -self.negamax(state, depth - 1, -beta, -alpha, ply + 1, stop_time)

            state.unmake_move(*move, prev)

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
                self.history[state.turn][move[0]][move[1]] += depth * depth
                break

        if len(self.tt) > 2_500_000:
            self.tt.clear()
        flag = 0 if alpha_orig < best_val < beta else (1 if best_val >= beta else 2)
        self.tt[state.zobrist] = (depth, flag, best_val, best_move)
        return best_val

    def solve(self, state, stop_time):
        self.nodes = 0
        self.timeout = False
        moves = state.get_moves()
        if len(moves) == 1:
            return moves[0], 1, 1, 0

        # Age history table slightly between turns
        for p in range(2):
            for b in range(9):
                for c in range(9):
                    self.history[p][b][c] >>= 1

        best_move = moves[0]
        completed_depth = 0
        best_score = 0

        for depth in range(1, 82):
            val = self.negamax(state, depth, -INF, INF, 0, stop_time)
            if self.timeout:
                break
            entry = self.tt.get(state.zobrist)
            if entry and entry[3] is not None:
                best_move = entry[3]
            completed_depth = depth
            best_score = val
            if abs(val) >= WIN_VAL - 100:
                break

        return best_move, completed_depth, self.nodes, best_score

# ==============================================================================
# 5. HYBRID GRANDMASTER ENGINE & DUAL-MODE RUNNER (ENGINE JSON + HUMAN CLI)
# ==============================================================================

class UltimateHybridEngine:
    def __init__(self):
        self.mcts = MCTSBrain()
        self.solver = AlphaBetaSolver()

    def choose_move(self, state, time_limit=1.0):
        # Opening Book Theory
        if state.ply == 0:
            return (4, 4), "BOOK (Center Opening)"
        if state.ply == 1 and state.active == 4:
            for c in (0, 2, 6, 8):
                if not ((state.p0[4] | state.p1[4]) & (1 << c)):
                    return (4, c), "BOOK (Corner Counter)"

        stop_time = time.perf_counter() + time_limit
        empty = state.empty_cells_count()

        if empty <= 30:
            move, depth, nodes, score = self.solver.solve(state, stop_time)
            return move, f"EXACT SOLVER | D={depth} | N={nodes:,} | E={score:+d}"
        else:
            ab_budget = time.perf_counter() + (time_limit * 0.35)
            ab_move, depth, nodes, score = self.solver.solve(state, ab_budget)
            if abs(score) >= WIN_VAL - 100:
                return ab_move, f"FORCED MATE | D={depth} | E={score:+d}"

            mcts_move, sims = self.mcts.search(state, stop_time)
            return mcts_move, f"HYBRID MCTS+AB | Sims={sims} | AB-D={depth}"

def print_human_board(state, human_char):
    x_owner = "You" if human_char == 'X' else "Engine"
    o_owner = "You" if human_char == 'O' else "Engine"

    print("\n" + "=" * 35)
    print(f"   X = {x_owner:<7} |   O = {o_owner}")
    print("=" * 35)
    for big_r in range(3):
        for small_r in range(3):
            row = []
            for big_c in range(3):
                b = big_r * 3 + big_c
                cells = []
                for small_c in range(3):
                    bit = 1 << (small_r * 3 + small_c)
                    if state.p0[b] & bit:
                        cells.append('X')
                    elif state.p1[b] & bit:
                        cells.append('O')
                    else:
                        cells.append('.')
                row.append(" ".join(cells))
            print("  " + " | ".join(row))
        if big_r < 2:
            print("  " + "-" * 25)
    print("=" * 35)

def play_vs_human(engine, think_time):
    print("=== GRANDMASTER V2 ULTIMATE TIC-TAC-TOE ===")

    while True:
        human_char = input("Choose your letter [X/O]: ").strip().upper()
        if human_char in ('X', 'O'):
            break
        print("Please enter X or O.")

    ai_char = 'O' if human_char == 'X' else 'X'
    human_turn = 0 if human_char == 'X' else 1
    ai_turn = 1 - human_turn

    while True:
        order = input("Who goes 1st? [1 = You, 2 = Engine]: ").strip()
        if order in ('1', '2'):
            break
        print("Please enter 1 or 2.")

    state = UltraState()
    state.turn = human_turn if order == '1' else ai_turn
    state.zobrist = ZOBRIST_TURN if state.turn == 1 else 0

    print(f"\nMatch Setup: You = {human_char} | Engine = {ai_char}")
    print(f"{'You (' + human_char + ')' if order == '1' else 'Engine (' + ai_char + ')'} go 1st!")

    while state.is_terminal() is None:
        print_human_board(state, human_char)
        valid = state.get_moves()

        if state.turn == human_turn:
            active_str = str(state.active) if state.active < 9 else "ANY (Free Choice)"
            print(f"Your turn ({human_char}) | Active board: {active_str}")
            while True:
                try:
                    b, c = map(int, input("Your move (board cell 0-8): ").split())
                    if (b, c) in valid:
                        state.make_move(b, c)
                        break
                    print("Illegal move. Check the active board and empty spaces.")
                except ValueError:
                    print("Format: 'board cell' (two numbers 0-8 separated by space, e.g., '4 0').")
        else:
            print(f"Engine's turn ({ai_char}) — thinking...")
            move, info = engine.choose_move(state, think_time)
            print(f"Engine ({ai_char}) plays board {move[0]}, cell {move[1]} [{info}]")
            state.make_move(*move)

    print_human_board(state, human_char)
    res = state.is_terminal()
    if res == 1:
        winner = "You (X)" if human_char == 'X' else "Engine (X)"
        print(f"Game Over — {winner} win!")
    elif res == -1:
        winner = "You (O)" if human_char == 'O' else "Engine (O)"
        print(f"Game Over — {winner} win!")
    else:
        print("Game Over — It's a Draw!")


def play_tournament_json(engine, think_time):
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue

        legal_moves = data.get("legal_moves", [])
        if not legal_moves:
            break

        state = UltraState.from_engine_json(data)
        move, info = engine.choose_move(state, think_time)
        chosen = [int(move[0]), int(move[1])]

        if chosen not in legal_moves:
            chosen = legal_moves[0]
            info += " [FALLBACK]"

        print(f"Turn {data.get('turn_number')} (P{data.get('player')}): {chosen} | {info}", file=sys.stderr, flush=True)
        print(json.dumps({"move": chosen}), flush=True)


def main():
    think_time = 1.0  # Default seconds per move
    if "--time" in sys.argv:
        idx = sys.argv.index("--time")
        if idx + 1 < len(sys.argv):
            try:
                think_time = float(sys.argv[idx + 1])
            except ValueError:
                pass

    engine = UltimateHybridEngine()

    if sys.stdin.isatty():
        play_vs_human(engine, think_time)
    else:
        play_tournament_json(engine, think_time)


if __name__ == "__main__":
    main()
