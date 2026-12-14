import math
import random

# Winning lines for any 3x3 grid
WIN_LINES = [
    (0, 1, 2), (3, 4, 5), (6, 7, 8),  # Rows
    (0, 3, 6), (1, 4, 7), (2, 5, 8),  # Cols
    (0, 4, 8), (2, 4, 6)              # Diagonals
]

# Positional weights (Center > Corners > Edges)
POS_WEIGHTS = [3, 2, 3, 2, 4, 2, 3, 2, 3]


class UltimateTTT:
    def __init__(self):
        # 9 small boards, each with 9 cells: ' ', 'X', or 'O'
        self.boards = [[' ' for _ in range(9)] for _ in range(9)]
        # Status of each big board cell: ' ', 'X', 'O', or 'D' (Draw)
        self.macro = [' ' for _ in range(9)]
        # Index (0-8) of the required small board, or None if free choice
        self.active_board = None
        self.turn = 'X'

    def check_3x3(self, grid):
        for a, b, c in WIN_LINES:
            if grid[a] in ('X', 'O') and grid[a] == grid[b] == grid[c]:
                return grid[a]
        if ' ' not in grid:
            return 'D'
        return ' '

    def get_valid_moves(self):
        moves = []
        if self.active_board is not None and self.macro[self.active_board] == ' ':
            boards_to_check = [self.active_board]
        else:
            boards_to_check = [i for i in range(9) if self.macro[i] == ' ']

        for b in boards_to_check:
            for c in range(9):
                if self.boards[b][c] == ' ':
                    moves.append((b, c))
        return moves

    def make_move(self, board_idx, cell_idx):
        self.boards[board_idx][cell_idx] = self.turn
        self.macro[board_idx] = self.check_3x3(self.boards[board_idx])

        # Determine next active board
        if self.macro[cell_idx] == ' ':
            self.active_board = cell_idx
        else:
            self.active_board = None

        self.turn = 'O' if self.turn == 'X' else 'X'

    def clone(self):
        copy = UltimateTTT()
        copy.boards = [b[:] for b in self.boards]
        copy.macro = self.macro[:]
        copy.active_board = self.active_board
        copy.turn = self.turn
        return copy

    def evaluate(self, ai_player):
        opp = 'O' if ai_player == 'X' else 'X'
        winner = self.check_3x3(self.macro)
        if winner == ai_player:
            return 100000
        elif winner == opp:
            return -100000
        elif winner == 'D':
            return 0

        score = 0

        # 1. Macro-board control (winning big squares)
        for i in range(9):
            if self.macro[i] == ai_player:
                score += 100 * POS_WEIGHTS[i]
            elif self.macro[i] == opp:
                score -= 100 * POS_WEIGHTS[i]

        # 2. Macro-board two-in-a-row threats
        score += self._eval_lines(self.macro, ai_player, opp) * 250

        # 3. Micro-board progress on open boards
        for b in range(9):
            if self.macro[b] == ' ':
                score += self._eval_lines(self.boards[b], ai_player, opp) * 15
                for c in range(9):
                    if self.boards[b][c] == ai_player:
                        score += POS_WEIGHTS[c] * 2
                    elif self.boards[b][c] == opp:
                        score -= POS_WEIGHTS[c] * 2

        # 4. Penalize giving the opponent a free move anywhere
        if self.active_board is None:
            if self.turn == opp:
                score -= 80
            else:
                score += 80

        return score

    def _eval_lines(self, grid, ai, opp):
        line_score = 0
        for a, b, c in WIN_LINES:
            line = [grid[a], grid[b], grid[c]]
            if line.count(ai) == 2 and line.count(' ') == 1:
                line_score += 1
            elif line.count(opp) == 2 and line.count(' ') == 1:
                line_score -= 1
        return line_score

    def print_board(self):
        print("\n" + "=" * 25)
        for big_row in range(3):
            for small_row in range(3):
                row_str = []
                for big_col in range(3):
                    b_idx = big_row * 3 + big_col
                    start = small_row * 3
                    cells = self.boards[b_idx][start:start + 3]
                    row_str.append(" ".join(c if c != ' ' else '.' for c in cells))
                print(" | ".join(row_str))
            if big_row < 2:
                print("-" * 25)
        print("=" * 25)
        print(f"Macro status: {self.macro}")


def minimax(game, depth, alpha, beta, maximizing, ai_player):
    winner = game.check_3x3(game.macro)
    if depth == 0 or winner != ' ':
        return game.evaluate(ai_player), None

    moves = game.get_valid_moves()
    if not moves:
        return 0, None

    # Shuffle slightly so equal moves have variety
    random.shuffle(moves)
    best_move = moves[0]

    if maximizing:
        max_eval = -math.inf
        for move in moves:
            child = game.clone()
            child.make_move(*move)
            ev, _ = minimax(child, depth - 1, alpha, beta, False, ai_player)
            if ev > max_eval:
                max_eval = ev
                best_move = move
            alpha = max(alpha, ev)
            if beta <= alpha:
                break
        return max_eval, best_move
    else:
        min_eval = math.inf
        for move in moves:
            child = game.clone()
            child.make_move(*move)
            ev, _ = minimax(child, depth - 1, alpha, beta, True, ai_player)
            if ev < min_eval:
                min_eval = ev
                best_move = move
            beta = min(beta, ev)
            if beta <= alpha:
                break
        return min_eval, best_move


def play():
    game = UltimateTTT()
    ai_player = 'O'
    search_depth = 4  # Increase to 5 for stronger/slower AI

    print("You are X. AI is O. Boards and cells are indexed 0-8 (top-left to bottom-right).")
    while game.check_3x3(game.macro) == ' ':
        game.print_board()
        valid = game.get_valid_moves()

        if game.turn != ai_player:
            print(f"Active board: {game.active_board if game.active_board is not None else 'ANY'}")
            while True:
                try:
                    raw = input("Enter board and cell (e.g. '4 4'): ").split()
                    move = (int(raw[0]), int(raw[1]))
                    if move in valid:
                        game.make_move(*move)
                        break
                    print("Invalid move. Try again.")
                except (ValueError, IndexError):
                    print("Format: two numbers 0-8 separated by space.")
        else:
            print("AI is thinking...")
            _, move = minimax(game, search_depth, -math.inf, math.inf, True, ai_player)
            print(f"AI plays board {move[0]}, cell {move[1]}")
            game.make_move(*move)

    game.print_board()
    result = game.check_3x3(game.macro)
    print("Draw!" if result == 'D' else f"{result} wins!")


if __name__ == "__main__":
    play()
