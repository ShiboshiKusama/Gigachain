import hashlib
import time
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Chain constants
# NOTE: SHA-256 is used as a prototype placeholder only.
#       The final hash function will be evaluated for CPU-friendliness
#       before any real network launch.
# ---------------------------------------------------------------------------

BLOCK_REWARD = 50

# Number of leading hex zeros required for a valid block hash (initial).
# Dynamic adjustment applies after DIFFICULTY_ADJUST_INTERVAL blocks.
INITIAL_DIFFICULTY = 4
DIFFICULTY = INITIAL_DIFFICULTY  # backward-compatible alias for the initial value
MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 6
DIFFICULTY_ADJUST_INTERVAL = 20  # retarget every N blocks
TARGET_BLOCK_TIME = 10           # seconds per block (target)

COINBASE_TX_ID = "0" * 64  # sentinel: marks a coinbase input

# Coinbase outputs cannot be spent until creation_height + COINBASE_MATURITY.
COINBASE_MATURITY = 5

# Reject blocks whose timestamp is more than this many seconds ahead of local time.
MAX_FUTURE_SKEW = 2 * 3600  # 2 hours

# Max JSON payload size for a single peer message (length-prefix framing).
MAX_MESSAGE_SIZE = 4 * 1024 * 1024  # 4 MiB

# Resource caps (DoS / spam bounds for the prototype network).
MAX_TXS_PER_BLOCK = 100          # non-coinbase txs a miner may include
MAX_MEMPOOL_SIZE = 1000          # pending txs retained per node
MAX_BLOCK_BYTES = 100_000        # max JSON-serialized block size (bytes)

# Networking (Milestone 3 / 8)
RATE_LIMIT_MAX = 60              # max inbound messages per IP per window
RATE_LIMIT_WINDOW = 10.0         # seconds
PEER_PING_INTERVAL = 15.0        # seconds between keepalive / sync probes
CONNECT_TIMEOUT = 5.0            # seconds for outbound TCP
MAX_PEERS = 50                   # hard cap on peer book size
MAX_PEERS_EXCHANGE = 32          # max peers returned in PEERS message


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Output:
    recipient: str   # address string
    amount: int


@dataclass
class UTXO:
    """An unspent output with chain metadata for maturity checks."""
    recipient: str
    amount: int
    height: int = 0
    is_coinbase: bool = False


@dataclass
class Input:
    tx_id: str
    output_index: int
    # Phase 3: signature fields.
    # Both are empty string for coinbase inputs and for unsigned inputs.
    signature: str = ""       # DER signature hex
    public_key: str = ""      # compressed public key hex


@dataclass
class Transaction:
    inputs: list[Input]
    outputs: list[Output]
    data: str = ""          # hex-encoded inscription data; empty string = no inscription
    tx_id: str = field(default="", init=False)

    def __post_init__(self):
        if self.data:
            if self.data.startswith("0x") or self.data.startswith("0X"):
                self.data = self.data[2:]
            self.data = self.data.lower()
            try:
                bytes.fromhex(self.data)
            except ValueError:
                raise ValueError(f"Transaction.data is not valid hex: {self.data!r}")
        self.tx_id = compute_tx_id(self)


@dataclass
class Block:
    index: int
    timestamp: int
    previous_hash: str
    transactions: list[Transaction]
    nonce: int = 0
    merkle_root: str = field(default="", init=False)
    hash: str = field(default="", init=False)

    def __post_init__(self):
        self.merkle_root = compute_merkle_root(self.transactions)
        self.hash = compute_block_hash(self)


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def _sha256(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def compute_tx_id(tx: Transaction) -> str:
    # Signatures are excluded: tx_id commits to inputs, outputs, and inscription data.
    # data="" for non-inscription transactions; the format is always deterministic.
    inputs_part = ",".join(f"{i.tx_id}:{i.output_index}" for i in tx.inputs)
    outputs_part = ",".join(f"{o.recipient}:{o.amount}" for o in tx.outputs)
    return _sha256(f"{inputs_part}|{outputs_part}|{tx.data}")


def compute_merkle_root(transactions: list[Transaction]) -> str:
    if not transactions:
        return "0" * 64
    hashes = [tx.tx_id for tx in transactions]
    while len(hashes) > 1:
        if len(hashes) % 2 == 1:
            hashes.append(hashes[-1])  # duplicate last if odd
        hashes = [_sha256(hashes[i] + hashes[i + 1]) for i in range(0, len(hashes), 2)]
    return hashes[0]


def compute_block_hash(block: Block) -> str:
    serialized = f"{block.index}:{block.timestamp}:{block.previous_hash}:{block.nonce}:{block.merkle_root}"
    return _sha256(serialized)


def meets_target(hash_hex: str, difficulty: int = DIFFICULTY) -> bool:
    """Return True if hash_hex starts with `difficulty` leading zero hex chars."""
    return hash_hex.startswith("0" * difficulty)


# ---------------------------------------------------------------------------
# Constructors
# ---------------------------------------------------------------------------

def make_coinbase(miner_address: str, block_index: int, fees: int = 0) -> Transaction:
    """Coinbase transaction. Uses a sentinel input encoding block height
    to ensure unique tx_id per block. Coinbase inputs are unsigned.
    `fees` is the total transaction fees collected from the block."""
    return Transaction(
        inputs=[Input(tx_id=COINBASE_TX_ID, output_index=block_index)],
        outputs=[Output(recipient=miner_address, amount=BLOCK_REWARD + fees)],
    )


def new_genesis(miner_address: str = "genesis") -> Block:
    coinbase = make_coinbase(miner_address, 0)
    return Block(
        index=0,
        timestamp=int(time.time()),
        previous_hash="0" * 64,
        transactions=[coinbase],
    )
