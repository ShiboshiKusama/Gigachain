//! Header index, block connect/disconnect, locator-based headers-first walk.

use std::collections::HashMap;

use gigachain_crypto::hash256;
use gigachain_protocol::{Block, BlockHeader};
use thiserror::Error;

use crate::utxo::{BlockUndo, UtxoSet};
use crate::validate::{apply_block, undo_block, ConsensusError};
use crate::{compact_to_target, hash_meets_target, work_from_target};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PowMode {
    /// Tests / explicit skip. Never used on testnet or mainnet.
    #[default]
    None,
    /// hash256(header bytes) meets nBits. Genesis (height 0) is exempt.
    HeaderHash256,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct HeaderEntry {
    pub hash: [u8; 32],
    pub header: BlockHeader,
    pub height: u32,
    pub cumulative_work: [u8; 32],
}

pub fn header_hash(header: &BlockHeader) -> [u8; 32] {
    hash256(&header.encode())
}

pub fn add_work(prev: &[u8; 32], bits: u32) -> [u8; 32] {
    let w = work_from_target(&compact_to_target(bits));
    u256_add(prev, &w)
}

fn u256_add(a: &[u8; 32], b: &[u8; 32]) -> [u8; 32] {
    let mut out = [0u8; 32];
    let mut carry = 0u16;
    for i in (0..32).rev() {
        let s = u16::from(a[i]) + u16::from(b[i]) + carry;
        out[i] = s as u8;
        carry = s >> 8;
    }
    out
}

pub fn compare_work(a: &[u8; 32], b: &[u8; 32]) -> std::cmp::Ordering {
    a.as_slice().cmp(b.as_slice())
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ChainError {
    #[error(transparent)]
    Consensus(#[from] ConsensusError),
    #[error("unknown parent")]
    Orphan,
    #[error("duplicate block")]
    Duplicate,
    #[error("block body missing")]
    MissingBody,
}

/// Easy regtest nBits: target starts with 0x7fffff… so a few nonces suffice.
pub const REGTEST_NBITS: u32 = 0x207f_ffff;

pub fn mine_header(header: &mut BlockHeader) {
    let target = compact_to_target(header.n_bits);
    for _ in 0..u32::MAX {
        if hash_meets_target(&header_hash(header), &target) {
            return;
        }
        header.nonce = header.nonce.wrapping_add(1);
    }
}

pub fn check_pow(header: &BlockHeader, height: u32, mode: PowMode) -> Result<(), ConsensusError> {
    match mode {
        PowMode::None => Ok(()),
        PowMode::HeaderHash256 => {
            if height == 0 {
                return Ok(());
            }
            let target = compact_to_target(header.n_bits);
            if hash_meets_target(&header_hash(header), &target) {
                Ok(())
            } else {
                Err(ConsensusError::BadPow)
            }
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct MemoryChain {
    pub utxo: UtxoSet,
    headers: HashMap<[u8; 32], HeaderEntry>,
    by_height: Vec<[u8; 32]>,
    blocks: HashMap<[u8; 32], Block>,
    undo: HashMap<[u8; 32], BlockUndo>,
    pub pow: PowMode,
}

impl MemoryChain {
    pub fn new(pow: PowMode) -> Self {
        Self {
            pow,
            ..Self::default()
        }
    }

    pub fn height(&self) -> Option<u32> {
        self.by_height.len().checked_sub(1).map(|h| h as u32)
    }

    pub fn tip_hash(&self) -> Option<[u8; 32]> {
        self.by_height.last().copied()
    }

    pub fn tip_work(&self) -> [u8; 32] {
        self.tip_hash()
            .and_then(|h| self.headers.get(&h).map(|e| e.cumulative_work))
            .unwrap_or([0u8; 32])
    }

    pub fn get_header(&self, hash: &[u8; 32]) -> Option<&HeaderEntry> {
        self.headers.get(hash)
    }

    pub fn get_block(&self, hash: &[u8; 32]) -> Option<&Block> {
        self.blocks.get(hash)
    }

    pub fn has_block(&self, hash: &[u8; 32]) -> bool {
        self.blocks.contains_key(hash)
    }

    /// Bitcoin-style locator: tip, then exponentially older, ending at genesis.
    pub fn locator(&self) -> Vec<[u8; 32]> {
        let mut out = Vec::new();
        if self.by_height.is_empty() {
            return out;
        }
        let mut i = self.by_height.len() - 1;
        let mut step = 1usize;
        loop {
            out.push(self.by_height[i]);
            if i == 0 {
                break;
            }
            if out.len() > 10 {
                step = step.saturating_mul(2);
            }
            i = i.saturating_sub(step);
        }
        if out.last() != self.by_height.first() {
            out.push(self.by_height[0]);
        }
        out
    }

    /// Headers after the first locator hash we know, up to `limit` or `stop`.
    pub fn headers_after(&self, locator: &[[u8; 32]], stop: &[u8; 32], limit: usize) -> Vec<BlockHeader> {
        let from = locator
            .iter()
            .find_map(|h| self.headers.get(h).map(|e| e.height.saturating_add(1)))
            .unwrap_or(0);
        let mut out = Vec::new();
        for idx in from as usize..self.by_height.len() {
            if out.len() >= limit {
                break;
            }
            let hash = self.by_height[idx];
            if let Some(e) = self.headers.get(&hash) {
                out.push(e.header);
                if hash == *stop && *stop != [0u8; 32] {
                    break;
                }
            }
        }
        out
    }

    pub fn connect(&mut self, block: Block) -> Result<[u8; 32], ChainError> {
        let hash = header_hash(&block.header);
        if self.headers.contains_key(&hash) {
            return Err(ChainError::Duplicate);
        }
        let height = if self.by_height.is_empty() {
            if block.header.prev_hash != [0u8; 32] {
                return Err(ChainError::from(ConsensusError::BadPrev));
            }
            0
        } else {
            let parent = self
                .headers
                .get(&block.header.prev_hash)
                .ok_or(ChainError::Orphan)?;
            if Some(block.header.prev_hash) != self.tip_hash() {
                // Phase 2: only extend the tip. Reorg-by-work is headers-first + disconnect later.
                return Err(ChainError::from(ConsensusError::BadPrev));
            }
            parent.height + 1
        };
        check_pow(&block.header, height, self.pow)?;
        let mut next = self.utxo.clone();
        let undo = apply_block(&mut next, &block, height)?;
        self.utxo = next;
        let prev_work = if height == 0 {
            [0u8; 32]
        } else {
            self.headers
                .get(&block.header.prev_hash)
                .map(|e| e.cumulative_work)
                .unwrap_or([0u8; 32])
        };
        let work = if height == 0 {
            [0u8; 32]
        } else {
            add_work(&prev_work, block.header.n_bits)
        };
        self.headers.insert(
            hash,
            HeaderEntry {
                hash,
                header: block.header,
                height,
                cumulative_work: work,
            },
        );
        self.by_height.push(hash);
        self.undo.insert(hash, undo);
        self.blocks.insert(hash, block);
        Ok(hash)
    }

    pub fn disconnect_tip(&mut self) -> Result<(), ChainError> {
        let hash = self.tip_hash().ok_or(ChainError::MissingBody)?;
        let block = self.blocks.remove(&hash).ok_or(ChainError::MissingBody)?;
        let undo = self.undo.remove(&hash).ok_or(ChainError::MissingBody)?;
        undo_block(&mut self.utxo, &block, &undo);
        self.headers.remove(&hash);
        self.by_height.pop();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use gigachain_crypto::{p2pkh_keyhash, sign_ecdsa};
    use gigachain_protocol::{
        encode_bip34_height, encode_p2pkh_script_sig, merkle_root, p2pkh_script_pk, subsidy,
        Transaction, TxIn, TxOut, COINBASE_PREV_TXID, COINBASE_VOUT, SEQUENCE_FINAL, TX_VERSION_1,
    };
    use secp256k1::{PublicKey, Secp256k1, SecretKey};

    fn keys(b: u8) -> ([u8; 32], [u8; 33], [u8; 20]) {
        let secp = Secp256k1::new();
        let mut sk = [0u8; 32];
        sk[31] = b;
        let secret = SecretKey::from_slice(&sk).unwrap();
        let pk = PublicKey::from_secret_key(&secp, &secret).serialize();
        (sk, pk, p2pkh_keyhash(&pk))
    }

    fn coinbase(height: u32, value: u64, pk: Vec<u8>) -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(height),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut { value, script_pk: pk }],
            data: vec![],
            locktime: 0,
        }
    }

    fn block(prev: [u8; 32], txs: Vec<Transaction>) -> Block {
        let ids: Vec<_> = txs.iter().map(|t| t.txid()).collect();
        Block {
            header: BlockHeader {
                version: 1,
                prev_hash: prev,
                merkle_root: merkle_root(&ids),
                timestamp: 1_700_000_000 + txs.len() as u32,
                n_bits: REGTEST_NBITS,
                nonce: 0,
            },
            txs,
        }
    }

    fn spend(prev_txid: [u8; 32], vout: u32, value: u64, dest: [u8; 20], sk: [u8; 32], pk: [u8; 33]) -> Transaction {
        let mut tx = Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid,
                vout,
                script_sig: vec![],
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value,
                script_pk: p2pkh_script_pk(&dest),
            }],
            data: vec![],
            locktime: 0,
        };
        let msg = hash256(&tx.sighash_bytes());
        let sig = sign_ecdsa(&msg, &sk).unwrap();
        tx.inputs[0].script_sig = encode_p2pkh_script_sig(&sig, &pk);
        tx
    }

    #[test]
    fn genesis_and_subsidy_block() {
        let mut chain = MemoryChain::new(PowMode::None);
        let g = block( [0u8; 32], vec![coinbase(0, 0, vec![])]);
        chain.connect(g).unwrap();
        assert_eq!(chain.height(), Some(0));
        let (sk, pk, h) = keys(1);
        let b1 = block(
            chain.tip_hash().unwrap(),
            vec![coinbase(1, subsidy(1), p2pkh_script_pk(&h))],
        );
        chain.connect(b1).unwrap();
        assert_eq!(chain.utxo.total_value(), subsidy(1));
        let _ = (sk, pk);
    }

    #[test]
    fn same_block_spend_and_fee_to_coinbase() {
        let mut chain = MemoryChain::new(PowMode::None);
        let (_gsk, _gpk, gh) = keys(9);
        chain
            .connect(block([0u8; 32], vec![coinbase(0, 0, vec![])]))
            .unwrap();

        // Mature a coinbase over 100 blocks so we can spend it.
        let (sk, pk, kh) = keys(1);
        let mut parent = chain.tip_hash().unwrap();
        for h in 1..=101u32 {
            let pay = if h == 1 {
                p2pkh_script_pk(&kh)
            } else {
                p2pkh_script_pk(&gh)
            };
            let b = block(parent, vec![coinbase(h, subsidy(h), pay)]);
            parent = chain.connect(b).unwrap();
        }
        let cb1 = chain
            .get_block(&chain.by_height[1])
            .unwrap()
            .txs[0]
            .txid();

        let (sk2, pk2, kh2) = keys(2);
        let (sk3, _pk3, kh3) = keys(3);
        // First spend: 50 GIGA -> 40 to kh2 + 9 change to kh, fee 1 GIGA
        // 50 in → 40 out, fee 10; then 40 in → 39 out, fee 1.
        let t1 = spend(cb1, 0, 40 * 100_000_000, kh2, sk, pk);
        let t2 = spend(t1.txid(), 0, 39 * 100_000_000, kh3, sk2, pk2);
        let fees = 11 * 100_000_000;
        let height = 102;
        let cb = coinbase(height, subsidy(height) + fees, p2pkh_script_pk(&gh));
        let b = block(chain.tip_hash().unwrap(), vec![cb, t1, t2]);
        chain.connect(b).unwrap();
        let _ = sk3;
        assert!(chain.utxo.len() >= 3);
    }

    #[test]
    fn reject_immature_and_badsig() {
        let mut chain = MemoryChain::new(PowMode::None);
        let (sk, pk, kh) = keys(1);
        chain
            .connect(block([0u8; 32], vec![coinbase(0, 0, vec![])]))
            .unwrap();
        let b1 = block(
            chain.tip_hash().unwrap(),
            vec![coinbase(1, subsidy(1), p2pkh_script_pk(&kh))],
        );
        chain.connect(b1.clone()).unwrap();
        let cb = b1.txs[0].txid();
        let (sk2, _pk2, kh2) = keys(2);
        let t = spend(cb, 0, subsidy(1) - 1000, kh2, sk, pk);
        let blk = block(
            chain.tip_hash().unwrap(),
            vec![coinbase(2, subsidy(2), p2pkh_script_pk(&kh)), t],
        );
        assert_eq!(
            chain.connect(blk).unwrap_err(),
            ChainError::Consensus(ConsensusError::ImmatureCoinbase)
        );
        let _ = sk2;
    }

    #[test]
    fn locator_and_headers_after() {
        let mut chain = MemoryChain::new(PowMode::None);
        chain
            .connect(block([0u8; 32], vec![coinbase(0, 0, vec![])]))
            .unwrap();
        let (_sk, _pk, kh) = keys(1);
        for h in 1..=5u32 {
            let b = block(
                chain.tip_hash().unwrap(),
                vec![coinbase(h, subsidy(h), p2pkh_script_pk(&kh))],
            );
            chain.connect(b).unwrap();
        }
        let loc = chain.locator();
        assert_eq!(loc.first(), chain.tip_hash().as_ref());
        assert_eq!(loc.last().copied(), Some(chain.by_height[0]));
        let genesis = chain.by_height[0];
        let rest = chain.headers_after(&[genesis], &[0u8; 32], 10);
        assert_eq!(rest.len(), 5);
    }

    #[test]
    fn disconnect_restores_utxo() {
        let mut chain = MemoryChain::new(PowMode::None);
        let (_sk, _pk, kh) = keys(1);
        chain
            .connect(block([0u8; 32], vec![coinbase(0, 0, vec![])]))
            .unwrap();
        chain
            .connect(block(
                chain.tip_hash().unwrap(),
                vec![coinbase(1, subsidy(1), p2pkh_script_pk(&kh))],
            ))
            .unwrap();
        let before = chain.utxo.total_value();
        chain
            .connect(block(
                chain.tip_hash().unwrap(),
                vec![coinbase(2, subsidy(2), p2pkh_script_pk(&kh))],
            ))
            .unwrap();
        chain.disconnect_tip().unwrap();
        assert_eq!(chain.height(), Some(1));
        assert_eq!(chain.utxo.total_value(), before);
    }
}
