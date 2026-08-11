"""
Difficulty adjustment and cumulative chain work.

Difficulty is the number of leading hex zero characters required in a block hash.
It starts at INITIAL_DIFFICULTY and retargets every DIFFICULTY_ADJUST_INTERVAL
blocks based on how long the previous window took versus TARGET_BLOCK_TIME.

Adjustment is discrete (±1 leading zero) and clamped to
[MIN_DIFFICULTY, MAX_DIFFICULTY] so the prototype stays mineable on a laptop.

Chain selection uses cumulative work (sum of per-block work), not length alone.
"""

from typing import List, Sequence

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


def block_work(difficulty: int) -> int:
    """
    Relative work for one block at the given leading-zero difficulty.

    Each extra hex zero multiplies the search space by 16, so work is 16**d.
    Genesis (not mined) should not call this; use 0 for height 0.
    """
    if difficulty < 0:
        return 0
    return 16 ** difficulty


def chain_work(chain: Sequence[Block]) -> int:
    """
    Total PoW on ``chain``: sum of work for each non-genesis block at the
    difficulty required for its height.
    """
    if not chain:
        return 0
    total = 0
    # chain[:i] is the prefix before block i
    blocks = list(chain)
    for i in range(1, len(blocks)):
        d = expected_difficulty(blocks[:i], i)
        total += block_work(d)
    return total


def compare_chains(a: Sequence[Block], b: Sequence[Block]) -> int:
    """
    Compare two fully-valid chains for selection.

    Returns:
        >0 if ``a`` is preferred, <0 if ``b`` is preferred, 0 if tied.

    Order of criteria:
        1. Higher cumulative work
        2. Longer length (tie-break)
        3. Lexicographically smaller tip hash (deterministic tie-break)
    """
    wa, wb = chain_work(a), chain_work(b)
    if wa != wb:
        return 1 if wa > wb else -1
    if len(a) != len(b):
        return 1 if len(a) > len(b) else -1
    if not a:
        return 0
    ha, hb = a[-1].hash, b[-1].hash
    if ha == hb:
        return 0
    return 1 if ha < hb else -1


def is_better_chain(candidate: Sequence[Block], current: Sequence[Block]) -> bool:
    """True if ``candidate`` should replace ``current``."""
    return compare_chains(candidate, current) > 0
