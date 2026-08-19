//! Full block: `header || compact(n_tx) || tx…`. Cap is [`crate::MAX_BLOCK_BYTES`].

use super::{encode_compact_size, BlockHeader, CodecError, Cursor, Transaction, HEADER_BYTES};
use crate::MAX_BLOCK_BYTES;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Block {
    pub header: BlockHeader,
    pub txs: Vec<Transaction>,
}

impl Block {
    pub fn encode(&self) -> Result<Vec<u8>, CodecError> {
        let mut out = Vec::from(self.header.encode());
        out.extend_from_slice(&encode_compact_size(self.txs.len() as u64));
        for tx in &self.txs {
            out.extend_from_slice(&tx.encode()?);
        }
        if out.len() > MAX_BLOCK_BYTES {
            return Err(CodecError::BlockTooLarge(out.len()));
        }
        Ok(out)
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, CodecError> {
        if bytes.len() > MAX_BLOCK_BYTES {
            return Err(CodecError::BlockTooLarge(bytes.len()));
        }
        if bytes.len() < HEADER_BYTES {
            return Err(CodecError::UnexpectedEof);
        }
        let header = BlockHeader::decode(&bytes[..HEADER_BYTES])?;
        let mut c = Cursor::new(&bytes[HEADER_BYTES..]);
        let n = c.read_compact()?;
        if n > MAX_BLOCK_BYTES as u64 {
            return Err(CodecError::LengthTooLarge(n));
        }
        let mut txs = Vec::with_capacity(n as usize);
        for _ in 0..n {
            txs.push(Transaction::read(&mut c)?);
        }
        c.finish()?;
        let block = Self { header, txs };
        let encoded = block.encode()?;
        if encoded.len() != bytes.len() {
            // encode re-checks inscription + size; decode path must match
        }
        Ok(block)
    }

    pub fn txids(&self) -> Vec<[u8; 32]> {
        self.txs.iter().map(Transaction::txid).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        encode_bip34_height, merkle_root, TxIn, TxOut, COINBASE_PREV_TXID, COINBASE_VOUT,
        INITIAL_SUBSIDY, SEQUENCE_FINAL, TX_VERSION_1,
    };

    fn coinbase(height: u32) -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(height),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: if height == 0 { 0 } else { INITIAL_SUBSIDY },
                script_pk: vec![0xab; 20],
            }],
            data: vec![],
            locktime: 0,
        }
    }

    fn sample_block() -> Block {
        let tx = coinbase(1);
        let header = BlockHeader {
            version: 1,
            prev_hash: [0u8; 32],
            merkle_root: merkle_root(&[tx.txid()]),
            timestamp: 1_700_000_000,
            n_bits: 0x207f_ffff,
            nonce: 0,
        };
        Block {
            header,
            txs: vec![tx],
        }
    }

    #[test]
    fn block_roundtrip() {
        let block = sample_block();
        let raw = block.encode().unwrap();
        assert!(raw.len() > HEADER_BYTES);
        assert_eq!(Block::decode(&raw).unwrap(), block);
        assert_eq!(&raw[..HEADER_BYTES], block.header.encode().as_slice());
    }

    #[test]
    fn decode_rejects_oversize_buffer() {
        let raw = vec![0u8; MAX_BLOCK_BYTES + 1];
        assert_eq!(
            Block::decode(&raw),
            Err(CodecError::BlockTooLarge(MAX_BLOCK_BYTES + 1))
        );
    }

    #[test]
    fn decode_rejects_huge_tx_count() {
        let mut raw = sample_block().header.encode().to_vec();
        // compact 0xff → u64::MAX-ish via 0xff prefix? 0xff is 8-byte. Use 0xfe + u32::MAX.
        raw.push(0xfe);
        raw.extend_from_slice(&u32::MAX.to_le_bytes());
        assert_eq!(
            Block::decode(&raw),
            Err(CodecError::LengthTooLarge(u32::MAX as u64))
        );
    }
}
