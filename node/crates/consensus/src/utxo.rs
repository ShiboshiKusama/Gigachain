//! In-memory UTXO set. Disk backend comes later; the apply/undo rules are the product.

use std::collections::HashMap;

use gigachain_protocol::{Transaction, COINBASE_MATURITY};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct OutPoint {
    pub txid: [u8; 32],
    pub vout: u32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Coin {
    pub value: u64,
    pub script_pk: Vec<u8>,
    pub height: u32,
    pub is_coinbase: bool,
}

impl Coin {
    pub fn mature_at(&self) -> u32 {
        if self.is_coinbase {
            self.height.saturating_add(COINBASE_MATURITY)
        } else {
            self.height
        }
    }

    pub fn is_spendable_at(&self, height: u32) -> bool {
        if !self.is_coinbase {
            return true;
        }
        height >= self.mature_at()
    }
}

#[derive(Clone, Debug, Default)]
pub struct UtxoSet {
    coins: HashMap<OutPoint, Coin>,
}

impl UtxoSet {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn len(&self) -> usize {
        self.coins.len()
    }

    pub fn is_empty(&self) -> bool {
        self.coins.is_empty()
    }

    pub fn get(&self, op: &OutPoint) -> Option<&Coin> {
        self.coins.get(op)
    }

    pub fn insert(&mut self, op: OutPoint, coin: Coin) {
        self.coins.insert(op, coin);
    }

    pub fn remove(&mut self, op: &OutPoint) -> Option<Coin> {
        self.coins.remove(op)
    }

    pub fn total_value(&self) -> u64 {
        self.coins.values().map(|c| c.value).sum()
    }

    /// Add outputs of `tx` at `height`. Coinbase outputs are marked immature.
    pub fn add_outputs(&mut self, tx: &Transaction, height: u32, is_coinbase: bool) {
        let txid = tx.txid();
        for (vout, out) in tx.outputs.iter().enumerate() {
            self.insert(
                OutPoint {
                    txid,
                    vout: vout as u32,
                },
                Coin {
                    value: out.value,
                    script_pk: out.script_pk.clone(),
                    height,
                    is_coinbase,
                },
            );
        }
    }
}

/// Coins spent by a connected block, in input order (skipping the coinbase dummy).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct BlockUndo {
    pub spent: Vec<(OutPoint, Coin)>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn coinbase_maturity_100() {
        let c = Coin {
            value: 1,
            script_pk: vec![0; 20],
            height: 1,
            is_coinbase: true,
        };
        assert!(!c.is_spendable_at(1));
        assert!(!c.is_spendable_at(100));
        assert!(c.is_spendable_at(101));
    }
}
