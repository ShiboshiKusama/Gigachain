"""
Difficulty adjustment.

Difficulty is the number of leading hex zero characters required in a block hash.
It starts at INITIAL_DIFFICULTY and retargets every DIFFICULTY_ADJUST_INTERVAL
blocks based on how long the previous window took versus TARGET_BLOCK_TIME.

Adjustment is discrete (±1 leading zero) and clamped to
[MIN_DIFFICULTY, MAX_DIFFICULTY] so the prototype stays mineable on a laptop.
"""

from typing import List

from .block import (
    Block,
    INITIAL_DIFFICULTY,
    MIN_DIFFICULTY,
    MAX_DIFFICULTY,
    DIFFICULTY_ADJUST_INTERVAL,
    TARGET_BLOCK_TIME,
)


def expected_difficulty(chain: List[Block], height: int) -> int:
    """
    Return the difficulty required for a block at ``height``.

    ``chain`` must contain the blocks at indices ``0 .. height-1``
    (i.e. everything before the block being mined/validated).
    Genesis (height 0) is not PoW-checked; the value returned for 0 is
    informational only.
    """
    if height <= 0:
        return INITIAL_DIFFICULTY

    diff = INITIAL_DIFFICULTY
    interval = DIFFICULTY_ADJUST_INTERVAL
    # Number of completed retarget windows before this height
    num_retargets = (height - 1) // interval

    for r in range(num_retargets):
        end = (r + 1) * interval
        start = end - interval
        if end >= len(chain) or start < 0 or start >= len(chain):
            break
        actual = chain[end].timestamp - chain[start].timestamp
        if actual < 1:
            actual = 1
        expected = interval * TARGET_BLOCK_TIME
        # Faster than 2× target → harder; slower than 2× → easier
        if actual < expected // 2:
            diff = min(MAX_DIFFICULTY, diff + 1)
        elif actual > expected * 2:
            diff = max(MIN_DIFFICULTY, diff - 1)

    return diff
