import sys
import json
import random


def choose_move(state):
    legal_moves = state["legal_moves"]

    # TODO: Implement your strategy here.
    return random.choice(legal_moves)


def main():
    for line in sys.stdin:
        try:
            state = json.loads(line)
            move = choose_move(state)

            print(json.dumps({"move": move}), flush=True)

        except Exception:
            # Fallback: choose a legal move if possible.
            try:
                print(json.dumps({"move": state["legal_moves"][0]}), flush=True)
            except Exception:
                print(json.dumps({"move": [-1, -1]}), flush=True)


if __name__ == "__main__":
    main()
