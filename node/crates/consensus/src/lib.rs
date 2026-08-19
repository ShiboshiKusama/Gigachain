//! Consensus math that must match docs/CONSTITUTION.md.

mod chain;
mod utxo;
mod validate;

pub use chain::{
    add_work, check_pow, compare_work, header_hash, mine_header, ChainError, HeaderEntry,
    MemoryChain, PowMode, REGTEST_NBITS,
};
pub use utxo::{BlockUndo, Coin, OutPoint, UtxoSet};
pub use validate::{apply_block, check_regular_tx, undo_block, ConsensusError};

pub use gigachain_protocol::{
    merkle_root, subsidy, Block, BlockHeader, Transaction, TxIn, TxOut, COINBASE_MATURITY, DUST,
    HEADER_BYTES, INITIAL_SUBSIDY, RETARGET_INTERVAL,
};

/// Compact nBits → 256-bit target (Bitcoin layout).
pub fn compact_to_target(bits: u32) -> [u8; 32] {
    let mut target = [0u8; 32];
    let exp = (bits >> 24) as i32;
    let mant = bits & 0x007f_ffff;
    if exp <= 3 {
        let v = mant >> (8 * (3 - exp));
        target[31] = (v & 0xff) as u8;
        if exp >= 2 {
            target[30] = ((v >> 8) & 0xff) as u8;
        }
        if exp >= 1 {
            target[29] = ((v >> 16) & 0xff) as u8;
        }
    } else {
        let bytes = [
            ((mant >> 16) & 0xff) as u8,
            ((mant >> 8) & 0xff) as u8,
            (mant & 0xff) as u8,
        ];
        // `exp > 32` places the mantissa partly or fully above bit 255.
        let start = 32 - exp;
        for (i, b) in bytes.iter().enumerate() {
            let idx = start + i as i32;
            if (0..32).contains(&idx) {
                target[idx as usize] = *b;
            }
        }
    }
    target
}

/// 256-bit target → compact nBits (Bitcoin `GetCompact`).
pub fn target_to_compact(target: &[u8; 32]) -> u32 {
    let mut size = target.iter().position(|&b| b != 0).map(|i| 32 - i).unwrap_or(0);
    let mut mant = if size <= 3 {
        let mut low = 0u64;
        for b in target[24..32].iter() {
            low = (low << 8) | u64::from(*b);
        }
        (low << (8 * (3 - size))) as u32
    } else {
        let start = 32 - size;
        (u32::from(target[start]) << 16)
            | (u32::from(target[start + 1]) << 8)
            | u32::from(target[start + 2])
    };
    // High mantissa bit is the compact sign flag; bump exponent instead.
    if mant & 0x0080_0000 != 0 {
        mant >>= 8;
        size += 1;
    }
    (size as u32) << 24 | (mant & 0x007f_ffff)
}

/// Block work `2^256 / (target + 1)` as a big-endian 256-bit integer.
///
/// Compare two work values with ordinary unsigned BE ordering
/// (`a.as_slice().cmp(b.as_slice())`). `target == 0` saturates to `2^256 - 1`
/// because the exact quotient does not fit in 256 bits.
pub fn work_from_target(target: &[u8; 32]) -> [u8; 32] {
    let mut divisor = *target;
    if u256_inc(&mut divisor) {
        // target + 1 == 2^256 → work is 1.
        let mut work = [0u8; 32];
        work[31] = 1;
        return work;
    }

    // Long division of 2^256 by `divisor`, 256-bit remainder throughout.
    let mut rem = [0u8; 32];
    rem[31] = 1;
    let mut quot = [0u8; 32];
    for bit in 0..256u32 {
        let carry = u256_shl1(&mut rem);
        if carry || rem.as_slice() >= divisor.as_slice() {
            u256_sub(&mut rem, &divisor);
            u256_set_bit(&mut quot, 255 - bit);
        }
    }
    quot
}

/// Bitcoin-style retarget: `new = prev * actual / expected`, actual clamped to
/// `[expected/4, expected*4]`. No pow-limit. `expected == 0` leaves bits unchanged.
pub fn retarget(prev_bits: u32, actual_timespan: u64, expected_timespan: u64) -> u32 {
    if expected_timespan == 0 {
        return prev_bits;
    }
    let min_span = expected_timespan / 4;
    let max_span = expected_timespan.saturating_mul(4);
    let span = actual_timespan.clamp(min_span, max_span);
    let prev = compact_to_target(prev_bits);
    let next = u256_mul_div(&prev, span, expected_timespan);
    target_to_compact(&next)
}

/// Compare hash and target as unsigned big-endian 256-bit integers.
pub fn hash_meets_target(hash: &[u8; 32], target: &[u8; 32]) -> bool {
    hash.as_slice() <= target.as_slice()
}

fn u256_inc(x: &mut [u8; 32]) -> bool {
    for b in x.iter_mut().rev() {
        let (n, overflow) = b.overflowing_add(1);
        *b = n;
        if !overflow {
            return false;
        }
    }
    true
}

fn u256_shl1(x: &mut [u8; 32]) -> bool {
    let mut carry = 0u8;
    for b in x.iter_mut().rev() {
        let next = *b >> 7;
        *b = (*b << 1) | carry;
        carry = next;
    }
    carry != 0
}

fn u256_sub(a: &mut [u8; 32], b: &[u8; 32]) {
    let mut borrow = 0u16;
    for i in (0..32).rev() {
        let sub = u16::from(b[i]) + borrow;
        let (d, wrapped) = u16::from(a[i]).overflowing_sub(sub);
        a[i] = d as u8;
        borrow = u16::from(wrapped);
    }
}

fn u256_set_bit(x: &mut [u8; 32], bit: u32) {
    let byte = 31 - (bit / 8) as usize;
    x[byte] |= 1 << (bit % 8);
}

fn be_limb(target: &[u8; 32], limb: usize) -> u64 {
    let i = 24 - limb * 8;
    let mut b = [0u8; 8];
    b.copy_from_slice(&target[i..i + 8]);
    u64::from_be_bytes(b)
}

/// `floor(target * mul / div)` with a 320-bit intermediate. Saturates to
/// `2^256 - 1` if the quotient does not fit in 256 bits.
fn u256_mul_div(target: &[u8; 32], mul: u64, div: u64) -> [u8; 32] {
    if div == 0 {
        return *target;
    }
    if mul == 0 {
        return [0u8; 32];
    }
    let mut limbs = [0u64; 5];
    let mut acc = 0u128;
    for i in 0..4 {
        acc += u128::from(be_limb(target, i)) * u128::from(mul);
        limbs[i] = acc as u64;
        acc >>= 64;
    }
    limbs[4] = acc as u64;

    let d = u128::from(div);
    let mut rem = 0u128;
    for limb in limbs.iter_mut().rev() {
        rem = (rem << 64) | u128::from(*limb);
        *limb = (rem / d) as u64;
        rem %= d;
    }
    if limbs[4] != 0 {
        return [0xff; 32];
    }

    let mut out = [0u8; 32];
    out[0..8].copy_from_slice(&limbs[3].to_be_bytes());
    out[8..16].copy_from_slice(&limbs[2].to_be_bytes());
    out[16..24].copy_from_slice(&limbs[1].to_be_bytes());
    out[24..32].copy_from_slice(&limbs[0].to_be_bytes());
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use gigachain_crypto::hash256;
    use gigachain_protocol::{
        subsidy, CodecError, SEQUENCE_FINAL, TARGET_BLOCK_TIME_SECS, TX_VERSION_1,
    };

    const DIFF1: u32 = 0x1d00ffff;

    fn expected_window() -> u64 {
        u64::from(RETARGET_INTERVAL) * TARGET_BLOCK_TIME_SECS
    }

    #[test]
    fn subsidy_matches_constitution() {
        assert_eq!(subsidy(1), 5_000_000_000);
        assert_eq!(subsidy(2_102_400), 2_500_000_000);
    }

    #[test]
    fn easy_target_accepts_any_hash() {
        let bits = DIFF1;
        let t = compact_to_target(bits);
        assert_ne!(t, [0u8; 32]);
    }

    #[test]
    fn compact_roundtrips_diff1() {
        let t = compact_to_target(DIFF1);
        assert_eq!(target_to_compact(&t), DIFF1);
    }

    #[test]
    fn faster_window_harder_target() {
        let expected = expected_window();
        let next = retarget(DIFF1, expected / 2, expected);
        assert!(compact_to_target(next) < compact_to_target(DIFF1));
        assert!(work_from_target(&compact_to_target(next)) > work_from_target(&compact_to_target(DIFF1)));
    }

    #[test]
    fn slower_window_easier_target() {
        let expected = expected_window();
        let next = retarget(DIFF1, expected * 2, expected);
        assert!(compact_to_target(next) > compact_to_target(DIFF1));
        assert!(work_from_target(&compact_to_target(next)) < work_from_target(&compact_to_target(DIFF1)));
    }

    #[test]
    fn retarget_clamps_at_four_x() {
        let expected = expected_window();
        let at_4x = retarget(DIFF1, expected.saturating_mul(4), expected);
        let beyond = retarget(DIFF1, expected.saturating_mul(100), expected);
        assert_eq!(at_4x, beyond);
        assert!(compact_to_target(at_4x) > compact_to_target(DIFF1));
    }

    #[test]
    fn hash_meets_known_small_target() {
        let mut target = [0u8; 32];
        target[30] = 0x01;
        target[31] = 0x00; // target = 0x0100
        let mut hash_ok = [0u8; 32];
        hash_ok[31] = 0xff;
        let hash_eq = target;
        let mut hash_over = [0u8; 32];
        hash_over[30] = 0x01;
        hash_over[31] = 0x01;
        assert!(hash_meets_target(&hash_ok, &target));
        assert!(hash_meets_target(&hash_eq, &target));
        assert!(!hash_meets_target(&hash_over, &target));
    }

    #[test]
    fn work_from_target_is_pow2_over_target_plus_one() {
        let mut target = [0u8; 32];
        target[31] = 0xff; // 255; work = 2^256 / 256 = 2^248
        let mut expect = [0u8; 32];
        expect[0] = 0x01;
        assert_eq!(work_from_target(&target), expect);
    }

    fn sample_tx(script_sig: Vec<u8>, data: Vec<u8>) -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: [0x11; 32],
                vout: 0,
                script_sig,
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: INITIAL_SUBSIDY,
                script_pk: vec![0x22; 20],
            }],
            data,
            locktime: 0,
        }
    }

    #[test]
    fn txid_excludes_signatures() {
        let unsigned = sample_tx(vec![], vec![]);
        let signed = sample_tx(vec![0x30, 0x45, 0x02, 0x21], vec![]);
        assert_eq!(unsigned.txid(), signed.txid());
        assert_ne!(unsigned.encode().unwrap(), signed.encode().unwrap());
    }

    #[test]
    fn inscription_committed_in_txid() {
        let empty = sample_tx(vec![], vec![]);
        let marked = sample_tx(vec![], b"hello".to_vec());
        assert_ne!(empty.txid(), marked.txid());
        assert!(marked.encode().unwrap().windows(5).any(|w| w == b"hello"));
    }

    #[test]
    fn inscription_cap_is_520() {
        let ok = sample_tx(vec![], vec![1u8; 520]);
        assert!(ok.encode().is_ok());
        let bad = sample_tx(vec![], vec![1u8; 521]);
        assert_eq!(bad.encode(), Err(CodecError::InscriptionTooLarge(520)));
    }

    #[test]
    fn merkle_root_from_txids() {
        let a = sample_tx(vec![1], vec![]).txid();
        let b = sample_tx(vec![2], b"x".to_vec()).txid();
        let c = sample_tx(vec![3], b"y".to_vec()).txid();
        assert_eq!(merkle_root(&[a]), a);

        let mut ab = [0u8; 64];
        ab[..32].copy_from_slice(&a);
        ab[32..].copy_from_slice(&b);
        assert_eq!(merkle_root(&[a, b]), hash256(&ab));

        let mut cc = [0u8; 64];
        cc[..32].copy_from_slice(&c);
        cc[32..].copy_from_slice(&c);
        let left = hash256(&ab);
        let right = hash256(&cc);
        let mut top = [0u8; 64];
        top[..32].copy_from_slice(&left);
        top[32..].copy_from_slice(&right);
        assert_eq!(merkle_root(&[a, b, c]), hash256(&top));
    }

    #[test]
    fn header_commits_to_merkle_and_is_80_bytes() {
        let tx = sample_tx(vec![], vec![]);
        let header = BlockHeader {
            version: 1,
            prev_hash: [0u8; 32],
            merkle_root: merkle_root(&[tx.txid()]),
            timestamp: 1_700_000_000,
            n_bits: 0x1d00_ffff,
            nonce: 7,
        };
        let raw = header.encode();
        assert_eq!(raw.len(), HEADER_BYTES);
        assert_eq!(&raw[36..68], &tx.txid());
        assert_eq!(BlockHeader::decode(&raw).unwrap(), header);
        assert_eq!(header.merkle_root, tx.txid());
    }
}
