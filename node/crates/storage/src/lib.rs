//! In-memory chain store. Disk (headers + undo + UTXO) is the next persistence step.
//! JSON full-chain dumps are out of scope.

use gigachain_consensus::{MemoryChain, PowMode};

pub use gigachain_consensus::{ChainError, MemoryChain as MemoryStore};

/// Operator-facing constructor. Tests may pick [`PowMode::None`].
pub fn new_regtest() -> MemoryChain {
    MemoryChain::new(PowMode::None)
}

pub fn new_hashed_regtest() -> MemoryChain {
    MemoryChain::new(PowMode::HeaderHash256)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_chain() {
        let s = new_regtest();
        assert!(s.height().is_none());
    }
}
