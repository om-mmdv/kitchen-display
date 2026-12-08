"""The three statuses of a dish card and the allowed moves between them."""
NEW = "new"          # accepted in Wolt / Bolt
COOKING = "cooking"  # a cook has started (a cook must be chosen)
DONE = "done"        # finished

ALL_STATUSES = (NEW, COOKING, DONE)

ALLOWED_MOVES = {
    NEW: {COOKING},
    COOKING: {DONE, NEW},   # NEW = undo, for a wrong click
    DONE: set(),
}


class TransitionError(ValueError):
    """The requested move is not allowed."""


def check_move(current: str, target: str, cook_id) -> None:
    if target not in ALLOWED_MOVES.get(current, set()):
        raise TransitionError(f"cannot move a dish from '{current}' to '{target}'")
    if target == COOKING and cook_id is None:
        raise TransitionError("choose a cook before starting to cook")
