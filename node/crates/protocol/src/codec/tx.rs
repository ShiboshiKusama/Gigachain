//! Transaction wire format and txid (hash256 of the unsigned serialization).

use gigachain_crypto::hash256;

use super::{encode_compact_size, CodecError, Cursor};
use crate::MAX_INSCRIPTION_BYTES;

pub const TX_VERSION_1: u32 = 1;
pub const SEQUENCE_FINAL: u32 = 0xffff_ffff;
pub const COINBASE_PREV_TXID: [u8; 32] = [0u8; 32];
pub const COINBASE_VOUT: u32 = 0xffff_ffff;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TxIn {
    pub prev_txid: [u8; 32],
    pub vout: u32,
    pub script_sig: Vec<u8>,
    pub sequence: u32,
}

impl TxIn {
    pub fn is_coinbase(&self) -> bool {
        self.prev_txid == COINBASE_PREV_TXID && self.vout == COINBASE_VOUT
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TxOut {
    pub value: u64,
    pub script_pk: Vec<u8>,
}

/// Binary tx: version, inputs, outputs, data (0–520), locktime.
///
/// `script_pk` / `script_sig` are opaque byte strings (no script VM).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Transaction {
    pub version: u32,
    pub inputs: Vec<TxIn>,
    pub outputs: Vec<TxOut>,
    pub data: Vec<u8>,
    pub locktime: u32,
}

impl Transaction {
    pub fn is_coinbase(&self) -> bool {
        self.inputs.len() == 1 && self.inputs[0].is_coinbase()
    }

    /// Full wire encoding, including `script_sig`s. Rejects `data` longer than 520.
    pub fn encode(&self) -> Result<Vec<u8>, CodecError> {
        if self.data.len() > MAX_INSCRIPTION_BYTES {
            return Err(CodecError::InscriptionTooLarge(MAX_INSCRIPTION_BYTES));
        }
        Ok(self.serialize(true))
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, CodecError> {
        let mut c = Cursor::new(bytes);
        let tx = Self::read(&mut c)?;
        c.finish()?;
        Ok(tx)
    }

    /// Signing-relevant bytes: same as wire, but every `script_sig` is empty.
    pub fn sighash_bytes(&self) -> Vec<u8> {
        self.serialize(false)
    }

    /// hash256 of the txid preimage.
    ///
    /// Regular spends: signatures (`script_sig`) are excluded.
    /// Coinbase: the BIP34 height lives in `script_sig` and **is** part of txid,
    /// otherwise every similar coinbase would collide.
    pub fn txid(&self) -> [u8; 32] {
        if self.is_coinbase() {
            hash256(&self.serialize(true))
        } else {
            hash256(&self.sighash_bytes())
        }
    }

    fn serialize(&self, include_sigs: bool) -> Vec<u8> {
        let mut out = Vec::new();
        out.extend_from_slice(&self.version.to_le_bytes());
        out.extend_from_slice(&encode_compact_size(self.inputs.len() as u64));
        for input in &self.inputs {
            out.extend_from_slice(&input.prev_txid);
            out.extend_from_slice(&input.vout.to_le_bytes());
            let sig = if include_sigs {
                input.script_sig.as_slice()
            } else {
                &[]
            };
            out.extend_from_slice(&encode_compact_size(sig.len() as u64));
            out.extend_from_slice(sig);
            out.extend_from_slice(&input.sequence.to_le_bytes());
        }
        out.extend_from_slice(&encode_compact_size(self.outputs.len() as u64));
        for output in &self.outputs {
            out.extend_from_slice(&output.value.to_le_bytes());
            out.extend_from_slice(&encode_compact_size(output.script_pk.len() as u64));
            out.extend_from_slice(&output.script_pk);
        }
        out.extend_from_slice(&encode_compact_size(self.data.len() as u64));
        out.extend_from_slice(&self.data);
        out.extend_from_slice(&self.locktime.to_le_bytes());
        out
    }

    pub(in crate::codec) fn read(c: &mut Cursor<'_>) -> Result<Self, CodecError> {
        let version = c.read_u32()?;
        let n_in = c.read_compact()?;
        if n_in > crate::MAX_MESSAGE_BYTES as u64 {
            return Err(CodecError::LengthTooLarge(n_in));
        }
        let mut inputs = Vec::with_capacity(n_in as usize);
        for _ in 0..n_in {
            inputs.push(TxIn {
                prev_txid: c.read_fixed()?,
                vout: c.read_u32()?,
                script_sig: c.read_var_bytes()?.to_vec(),
                sequence: c.read_u32()?,
            });
        }
        let n_out = c.read_compact()?;
        if n_out > crate::MAX_MESSAGE_BYTES as u64 {
            return Err(CodecError::LengthTooLarge(n_out));
        }
        let mut outputs = Vec::with_capacity(n_out as usize);
        for _ in 0..n_out {
            outputs.push(TxOut {
                value: c.read_u64()?,
                script_pk: c.read_var_bytes()?.to_vec(),
            });
        }
        let data = c.read_var_bytes()?.to_vec();
        if data.len() > MAX_INSCRIPTION_BYTES {
            return Err(CodecError::InscriptionTooLarge(MAX_INSCRIPTION_BYTES));
        }
        let locktime = c.read_u32()?;
        Ok(Self {
            version,
            inputs,
            outputs,
            data,
            locktime,
        })
    }
}

/// First coinbase push: CompactSize length + minimally encoded height (no OP_N).
pub fn encode_bip34_height(height: u32) -> Vec<u8> {
    let payload = encode_script_num(height as i64);
    let mut out = encode_compact_size(payload.len() as u64);
    out.extend_from_slice(&payload);
    out
}

/// Reads the first data push of `script_sig` as a BIP34-style height.
pub fn decode_bip34_height(script_sig: &[u8]) -> Result<u32, CodecError> {
    let mut c = Cursor::new(script_sig);
    let payload = c.read_var_bytes()?;
    let n = decode_script_num(payload)?;
    if n < 0 || n > u32::MAX as i64 {
        return Err(CodecError::BadCoinbaseHeight);
    }
    Ok(n as u32)
}

fn encode_script_num(n: i64) -> Vec<u8> {
    if n == 0 {
        return Vec::new();
    }
    let neg = n < 0;
    let mut abs = if neg { n.wrapping_neg() } else { n } as u64;
    let mut vch = Vec::new();
    while abs > 0 {
        vch.push((abs & 0xff) as u8);
        abs >>= 8;
    }
    if vch.last().copied().unwrap_or(0) & 0x80 != 0 {
        vch.push(if neg { 0x80 } else { 0x00 });
    } else if neg {
        if let Some(last) = vch.last_mut() {
            *last |= 0x80;
        }
    }
    vch
}

fn decode_script_num(payload: &[u8]) -> Result<i64, CodecError> {
    if payload.is_empty() {
        return Ok(0);
    }
    if payload.len() > 5 {
        return Err(CodecError::BadCoinbaseHeight);
    }
    let mut n = 0i64;
    for (i, b) in payload.iter().enumerate() {
        n |= (*b as i64) << (8 * i);
    }
    if payload[payload.len() - 1] & 0x80 != 0 {
        n &= !(0x80i64 << (8 * (payload.len() - 1)));
        n = -n;
    }
    let re = encode_script_num(n);
    if re.as_slice() != payload {
        return Err(CodecError::BadCoinbaseHeight);
    }
    Ok(n)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::INITIAL_SUBSIDY;

    fn h(s: &str) -> Vec<u8> {
        hex::decode(s.replace(' ', "")).unwrap()
    }

    fn hex32(s: &str) -> [u8; 32] {
        let v = hex::decode(s).unwrap();
        let mut a = [0u8; 32];
        a.copy_from_slice(&v);
        a
    }

    /// version=1, no ins/outs, empty data, locktime=0
    const EMPTY_TX: &str = "01000000 00 00 00 00000000";
    const EMPTY_TXID: &str = "6110250952ea9dbba9e296a31c5574395acf2c8e7727061cd4740426195b2131";

    /// 1-in / 1-out / 2-byte inscription. See constitution §6.1 field order.
    const SAMPLE_WIRE: &str = "\
        01000000\
        01\
        1111111111111111111111111111111111111111111111111111111111111111\
        07000000\
        02aabb\
        ffffffff\
        01\
        00f2052a01000000\
        142222222222222222222222222222222222222222\
        02dead\
        00000000";

    const SAMPLE_SIGHASH: &str = "\
        01000000\
        01\
        1111111111111111111111111111111111111111111111111111111111111111\
        07000000\
        00\
        ffffffff\
        01\
        00f2052a01000000\
        142222222222222222222222222222222222222222\
        02dead\
        00000000";

    const SAMPLE_TXID: &str = "e506b3810c3484b1f091a735af3b57899b5066e6c691807ed768054e56a366b4";

    fn sample() -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: [0x11; 32],
                vout: 7,
                script_sig: vec![0xaa, 0xbb],
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: INITIAL_SUBSIDY,
                script_pk: vec![0x22; 20],
            }],
            data: vec![0xde, 0xad],
            locktime: 0,
        }
    }

    #[test]
    fn empty_tx_handcrafted() {
        let tx = Transaction {
            version: 1,
            inputs: vec![],
            outputs: vec![],
            data: vec![],
            locktime: 0,
        };
        assert_eq!(tx.encode().unwrap(), h(EMPTY_TX));
        assert_eq!(tx.sighash_bytes(), h(EMPTY_TX));
        assert_eq!(tx.txid(), hex32(EMPTY_TXID));
        assert_eq!(Transaction::decode(&h(EMPTY_TX)).unwrap(), tx);
    }

    #[test]
    fn sample_wire_bytes() {
        let tx = sample();
        assert_eq!(tx.encode().unwrap(), h(SAMPLE_WIRE));
        assert_eq!(tx.sighash_bytes(), h(SAMPLE_SIGHASH));
        assert_eq!(tx.txid(), hex32(SAMPLE_TXID));
        assert_eq!(Transaction::decode(&h(SAMPLE_WIRE)).unwrap(), tx);
    }

    #[test]
    fn txid_ignores_script_sig() {
        let mut signed = sample();
        let unsigned_id = {
            let mut u = signed.clone();
            u.inputs[0].script_sig.clear();
            u.txid()
        };
        signed.inputs[0].script_sig = vec![0x30, 0x44, 0x02, 0x20];
        assert_eq!(signed.txid(), unsigned_id);
        assert_ne!(signed.encode().unwrap(), signed.sighash_bytes());
    }

    #[test]
    fn data_is_in_txid() {
        let mut tx = sample();
        let a = tx.txid();
        tx.data = b"xx".to_vec();
        assert_ne!(tx.txid(), a);
    }

    #[test]
    fn rejects_oversize_inscription() {
        let mut tx = sample();
        tx.data = vec![0u8; MAX_INSCRIPTION_BYTES + 1];
        assert_eq!(
            tx.encode(),
            Err(CodecError::InscriptionTooLarge(MAX_INSCRIPTION_BYTES))
        );

        // SAMPLE_WIRE ends with `02dead` + locktime; replace the data field.
        let prefix = &h(SAMPLE_WIRE)[..h(SAMPLE_WIRE).len() - 4 - 3];
        let mut crafted = prefix.to_vec();
        crafted.push(0xfd);
        crafted.extend_from_slice(&521u16.to_le_bytes());
        crafted.extend_from_slice(&vec![0u8; 521]);
        crafted.extend_from_slice(&0u32.to_le_bytes());
        assert_eq!(
            Transaction::decode(&crafted),
            Err(CodecError::InscriptionTooLarge(MAX_INSCRIPTION_BYTES))
        );
    }

    #[test]
    fn rejects_trailing_bytes() {
        let mut raw = h(EMPTY_TX);
        raw.push(0x00);
        assert_eq!(Transaction::decode(&raw), Err(CodecError::TrailingBytes));
    }

    #[test]
    fn coinbase_txid_includes_height() {
        let a = Transaction {
            version: 1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(1),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: INITIAL_SUBSIDY,
                script_pk: vec![0x22; 20],
            }],
            data: vec![],
            locktime: 0,
        };
        let mut b = a.clone();
        b.inputs[0].script_sig = encode_bip34_height(2);
        assert_ne!(a.txid(), b.txid());
    }

    #[test]
    fn coinbase_flags() {
        let tx = Transaction {
            version: 1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(16),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: INITIAL_SUBSIDY,
                script_pk: vec![0x22; 20],
            }],
            data: vec![],
            locktime: 0,
        };
        assert!(tx.is_coinbase());
        assert_eq!(decode_bip34_height(&tx.inputs[0].script_sig).unwrap(), 16);
    }

    #[test]
    fn bip34_height_vectors() {
        assert_eq!(encode_bip34_height(0), h("00"));
        assert_eq!(encode_bip34_height(1), h("01 01"));
        assert_eq!(encode_bip34_height(127), h("01 7f"));
        assert_eq!(encode_bip34_height(128), h("02 80 00"));
        assert_eq!(encode_bip34_height(255), h("02 ff 00"));
        assert_eq!(encode_bip34_height(256), h("02 00 01"));
        assert_eq!(encode_bip34_height(227_931), h("03 5b 7a 03"));
        for height in [0u32, 1, 16, 127, 128, 255, 256, 227_931, u32::MAX] {
            let enc = encode_bip34_height(height);
            assert_eq!(decode_bip34_height(&enc).unwrap(), height);
        }
    }

    #[test]
    fn hash256_empty_known() {
        assert_eq!(
            hash256(b""),
            hex32("5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456")
        );
    }
}
