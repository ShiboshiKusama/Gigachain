//! Block and transaction acceptance. Matches docs/CONSTITUTION.md §§6–7.

use gigachain_crypto::{hash256, p2pkh_keyhash, verify_ecdsa};
use gigachain_protocol::{
    decode_bip34_height, is_unspendable, merkle_root, parse_p2pkh_script_pk, parse_p2pkh_script_sig,
    subsidy, Block, Transaction, DUST, MAX_BLOCK_BYTES,
};
use thiserror::Error;

use crate::utxo::{BlockUndo, Coin, OutPoint, UtxoSet};

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConsensusError {
    #[error("block has no transactions")]
    EmptyBlock,
    #[error("first transaction must be coinbase")]
    MissingCoinbase,
    #[error("more than one coinbase")]
    ExtraCoinbase,
    #[error("coinbase height mismatch")]
    CoinbaseHeight,
    #[error("merkle root mismatch")]
    BadMerkle,
    #[error("block exceeds MAX_BLOCK_BYTES")]
    BlockTooLarge,
    #[error("output below dust or zero")]
    Dust,
    #[error("unspendable output not allowed here")]
    IllegalUnspendable,
    #[error("missing input")]
    MissingInput,
    #[error("double spend")]
    DoubleSpend,
    #[error("immature coinbase")]
    ImmatureCoinbase,
    #[error("bad signature or pubkey")]
    BadSpend,
    #[error("fee overflow or overspend")]
    Overspend,
    #[error("coinbase value is not subsidy+fees")]
    BadCoinbaseValue,
    #[error("previous header mismatch")]
    BadPrev,
    #[error("proof of work failed")]
    BadPow,
    #[error("header bits do not match expected retarget")]
    BadBits,
    #[error("{0}")]
    Codec(&'static str),
}

/// Validate a regular (non-coinbase) transaction against `utxo` at `height`.
/// Same-block coins already inserted into `utxo` are spendable.
pub fn check_regular_tx(
    tx: &Transaction,
    utxo: &UtxoSet,
    height: u32,
    spent_this_block: &mut std::collections::HashSet<OutPoint>,
) -> Result<(u64, u64, Vec<(OutPoint, Coin)>), ConsensusError> {
    if tx.is_coinbase() {
        return Err(ConsensusError::ExtraCoinbase);
    }
    if tx.inputs.is_empty() || tx.outputs.is_empty() {
        return Err(ConsensusError::Overspend);
    }
    check_outputs(tx, false)?;

    let mut in_value = 0u64;
    let mut consumed = Vec::new();
    let mut claimed = Vec::new();
    for input in &tx.inputs {
        let op = OutPoint {
            txid: input.prev_txid,
            vout: input.vout,
        };
        if !spent_this_block.insert(op) {
            return Err(ConsensusError::DoubleSpend);
        }
        claimed.push((op, input));
    }
    for (op, input) in claimed {
        let coin = utxo.get(&op).ok_or(ConsensusError::MissingInput)?;
        if !coin.is_spendable_at(height) {
            return Err(ConsensusError::ImmatureCoinbase);
        }
        verify_input(tx, input, coin)?;
        in_value = in_value
            .checked_add(coin.value)
            .ok_or(ConsensusError::Overspend)?;
        consumed.push((op, coin.clone()));
    }

    let out_value = output_value_sum(tx)?;
    if in_value < out_value {
        return Err(ConsensusError::Overspend);
    }
    Ok((in_value, out_value, consumed))
}

/// Sum output values with overflow checks. Wrapping `u64` addition would
/// accept two huge outputs whose wrapped total is ≤ inputs (CVE-2010-5139).
fn output_value_sum(tx: &Transaction) -> Result<u64, ConsensusError> {
    let mut total = 0u64;
    for out in &tx.outputs {
        total = total
            .checked_add(out.value)
            .ok_or(ConsensusError::Overspend)?;
    }
    Ok(total)
}

fn check_outputs(tx: &Transaction, allow_unspendable: bool) -> Result<(), ConsensusError> {
    for out in &tx.outputs {
        if is_unspendable(&out.script_pk) {
            if !allow_unspendable {
                return Err(ConsensusError::IllegalUnspendable);
            }
            continue;
        }
        if out.value < DUST {
            return Err(ConsensusError::Dust);
        }
        parse_p2pkh_script_pk(&out.script_pk).map_err(|_| ConsensusError::Codec("script_pk"))?;
    }
    Ok(())
}

fn verify_input(
    tx: &Transaction,
    input: &gigachain_protocol::TxIn,
    coin: &Coin,
) -> Result<(), ConsensusError> {
    if is_unspendable(&coin.script_pk) {
        return Err(ConsensusError::BadSpend);
    }
    let want = parse_p2pkh_script_pk(&coin.script_pk).map_err(|_| ConsensusError::BadSpend)?;
    let (sig, pubkey) = parse_p2pkh_script_sig(&input.script_sig).map_err(|_| ConsensusError::BadSpend)?;
    let got = p2pkh_keyhash(&pubkey);
    if got != want {
        return Err(ConsensusError::BadSpend);
    }
    let msg = hash256(&tx.sighash_bytes());
    match verify_ecdsa(&msg, &sig, &pubkey) {
        Ok(true) => Ok(()),
        _ => Err(ConsensusError::BadSpend),
    }
}

/// Structural + economic checks, then apply to a clone-friendly UTXO.
/// Returns undo data. Does not check header linkage or PoW.
pub fn apply_block(
    utxo: &mut UtxoSet,
    block: &Block,
    height: u32,
) -> Result<BlockUndo, ConsensusError> {
    if block.txs.is_empty() {
        return Err(ConsensusError::EmptyBlock);
    }
    let encoded = block.encode().map_err(|_| ConsensusError::BlockTooLarge)?;
    if encoded.len() > MAX_BLOCK_BYTES {
        return Err(ConsensusError::BlockTooLarge);
    }
    if !block.txs[0].is_coinbase() {
        return Err(ConsensusError::MissingCoinbase);
    }
    if block.txs.iter().skip(1).any(|t| t.is_coinbase()) {
        return Err(ConsensusError::ExtraCoinbase);
    }
    let ids = block.txids();
    if merkle_root(&ids) != block.header.merkle_root {
        return Err(ConsensusError::BadMerkle);
    }

    let cb = &block.txs[0];
    let cb_height =
        decode_bip34_height(&cb.inputs[0].script_sig).map_err(|_| ConsensusError::CoinbaseHeight)?;
    if cb_height != height {
        return Err(ConsensusError::CoinbaseHeight);
    }
    if cb.inputs.len() != 1 {
        return Err(ConsensusError::CoinbaseHeight);
    }
    // Genesis coinbase may be unspendable and value 0. Later coinbases pay p2pkh.
    check_outputs(cb, height == 0)?;
    // Reject wrapping sums before touching the UTXO set (CVE-2010-5139).
    let claimed = output_value_sum(cb)?;

    let mut spent = std::collections::HashSet::new();
    let mut undo = BlockUndo::default();
    let mut fees = 0u64;

    // Apply coinbase outputs first so order-of-application is defined.
    // They remain immature for COINBASE_MATURITY blocks.
    utxo.add_outputs(cb, height, true);

    for tx in block.txs.iter().skip(1) {
        let (vin, vout, consumed) = check_regular_tx(tx, utxo, height, &mut spent)?;
        for (op, coin) in &consumed {
            utxo.remove(op);
            undo.spent.push((op.clone(), coin.clone()));
        }
        utxo.add_outputs(tx, height, false);
        fees = fees
            .checked_add(vin - vout)
            .ok_or(ConsensusError::Overspend)?;
    }

    let expected = subsidy(height)
        .checked_add(fees)
        .ok_or(ConsensusError::BadCoinbaseValue)?;
    if claimed != expected {
        return Err(ConsensusError::BadCoinbaseValue);
    }
    Ok(undo)
}

pub fn undo_block(utxo: &mut UtxoSet, block: &Block, undo: &BlockUndo) {
    for tx in block.txs.iter().rev() {
        let txid = tx.txid();
        for vout in 0..tx.outputs.len() {
            utxo.remove(&OutPoint {
                txid,
                vout: vout as u32,
            });
        }
    }
    for (op, coin) in undo.spent.iter().rev() {
        utxo.insert(*op, coin.clone());
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::utxo::UtxoSet;
    use gigachain_protocol::{
        encode_bip34_height, BlockHeader, TxIn, TxOut, COINBASE_PREV_TXID, COINBASE_VOUT,
        INITIAL_SUBSIDY, SEQUENCE_FINAL, TX_VERSION_1,
    };

    fn coinbase_tx(height: u32, value: u64, script_pk: Vec<u8>) -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(height),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut { value, script_pk }],
            data: vec![],
            locktime: 0,
        }
    }

    fn wrap(txs: Vec<Transaction>) -> Block {
        let ids: Vec<_> = txs.iter().map(|t| t.txid()).collect();
        Block {
            header: BlockHeader {
                version: 1,
                prev_hash: [0u8; 32],
                merkle_root: merkle_root(&ids),
                timestamp: 1,
                n_bits: 0x207f_ffff,
                nonce: 0,
            },
            txs,
        }
    }

    #[test]
    fn genesis_value_zero() {
        let mut utxo = UtxoSet::new();
        let b = wrap(vec![coinbase_tx(0, 0, vec![])]);
        apply_block(&mut utxo, &b, 0).unwrap();
        assert_eq!(utxo.total_value(), 0);
    }

    #[test]
    fn rejects_duplicate_outpoint_in_one_tx() {
        let mut utxo = UtxoSet::new();
        let op = crate::utxo::OutPoint {
            txid: [0x11; 32],
            vout: 0,
        };
        utxo.insert(
            op,
            crate::utxo::Coin {
                value: 50_000,
                script_pk: vec![0x22; 20],
                height: 1,
                is_coinbase: false,
            },
        );
        let tx = Transaction {
            version: TX_VERSION_1,
            inputs: vec![
                TxIn {
                    prev_txid: op.txid,
                    vout: 0,
                    script_sig: vec![1],
                    sequence: SEQUENCE_FINAL,
                },
                TxIn {
                    prev_txid: op.txid,
                    vout: 0,
                    script_sig: vec![1],
                    sequence: SEQUENCE_FINAL,
                },
            ],
            outputs: vec![TxOut {
                value: 10_000,
                script_pk: vec![0x33; 20],
            }],
            data: vec![],
            locktime: 0,
        };
        let mut claimed = std::collections::HashSet::new();
        assert_eq!(
            check_regular_tx(&tx, &utxo, 10, &mut claimed),
            Err(ConsensusError::DoubleSpend)
        );
    }

    #[test]
    fn rejects_wrong_subsidy() {
        let mut utxo = UtxoSet::new();
        let b = wrap(vec![coinbase_tx(1, INITIAL_SUBSIDY + 1, vec![0x11; 20])]);
        assert_eq!(
            apply_block(&mut utxo, &b, 1),
            Err(ConsensusError::BadCoinbaseValue)
        );
    }

    #[test]
    fn output_value_sum_rejects_u64_overflow() {
        let tx = Transaction {
            version: TX_VERSION_1,
            inputs: vec![],
            outputs: vec![
                TxOut {
                    value: u64::MAX,
                    script_pk: vec![0x11; 20],
                },
                TxOut {
                    value: 1,
                    script_pk: vec![0x22; 20],
                },
            ],
            data: vec![],
            locktime: 0,
        };
        assert_eq!(output_value_sum(&tx), Err(ConsensusError::Overspend));
    }

    #[test]
    fn rejects_coinbase_output_sum_overflow() {
        // Two outputs whose wrapping u64 sum equals the height-1 subsidy.
        // Without checked addition this block would inflate by ~2^64 base units.
        let wrap_a = u64::MAX;
        let wrap_b = INITIAL_SUBSIDY.wrapping_add(1);
        assert_eq!(wrap_a.wrapping_add(wrap_b), INITIAL_SUBSIDY);

        let tx = Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(1),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![
                TxOut {
                    value: wrap_a,
                    script_pk: vec![0x11; 20],
                },
                TxOut {
                    value: wrap_b,
                    script_pk: vec![0x22; 20],
                },
            ],
            data: vec![],
            locktime: 0,
        };
        let mut utxo = UtxoSet::new();
        assert_eq!(
            apply_block(&mut utxo, &wrap(vec![tx]), 1),
            Err(ConsensusError::Overspend)
        );
        assert_eq!(utxo.len(), 0);
    }
}
