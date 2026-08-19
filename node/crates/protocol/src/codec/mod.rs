//! Binary transaction and block-header encodings.
//!
//! Layout is little-endian integers + Bitcoin CompactSize lengths. JSON is not
//! a consensus encoding.
//!
//! Header bytes: `version || prev_hash || merkle_root || timestamp || nBits || nonce`.
//! `extra_nonce_root` is reserved for a later PoW extension and is not serialized.

mod block;
mod compact;
mod header;
mod merkle;
mod script;
mod tx;

pub use block::Block;
pub use compact::{decode_compact_size, encode_compact_size};
pub use header::{BlockHeader, HEADER_BYTES};
pub use merkle::merkle_root;
pub use script::{
    encode_p2pkh_script_sig, is_unspendable, p2pkh_script_pk, parse_p2pkh_script_pk,
    parse_p2pkh_script_sig, COMPRESSED_PUBKEY_LEN, KEYHASH_LEN,
};
pub use tx::{
    decode_bip34_height, encode_bip34_height, Transaction, TxIn, TxOut, COINBASE_PREV_TXID,
    COINBASE_VOUT, SEQUENCE_FINAL, TX_VERSION_1,
};

use thiserror::Error;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum CodecError {
    #[error("unexpected end of buffer")]
    UnexpectedEof,
    #[error("non-canonical compact size")]
    NonCanonicalCompactSize,
    #[error("length {0} exceeds decode cap")]
    LengthTooLarge(u64),
    #[error("inscription exceeds {0} bytes")]
    InscriptionTooLarge(usize),
    #[error("trailing bytes after decoded object")]
    TrailingBytes,
    #[error("invalid header length {0} (want {HEADER_BYTES})")]
    BadHeaderLength(usize),
    #[error("invalid BIP34 height encoding")]
    BadCoinbaseHeight,
    #[error("block serialized size {0} exceeds cap")]
    BlockTooLarge(usize),
    #[error("invalid p2pkh script")]
    BadScript,
}

/// Reader over a byte slice. Lengths may not exceed [`crate::MAX_MESSAGE_BYTES`].
pub(crate) struct Cursor<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Cursor<'a> {
    pub(crate) fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    pub(crate) fn remaining(&self) -> usize {
        self.buf.len() - self.pos
    }

    pub(crate) fn finish(self) -> Result<(), CodecError> {
        if self.pos == self.buf.len() {
            Ok(())
        } else {
            Err(CodecError::TrailingBytes)
        }
    }

    pub(crate) fn read_u8(&mut self) -> Result<u8, CodecError> {
        if self.pos >= self.buf.len() {
            return Err(CodecError::UnexpectedEof);
        }
        let b = self.buf[self.pos];
        self.pos += 1;
        Ok(b)
    }

    pub(crate) fn read_exact(&mut self, n: usize) -> Result<&'a [u8], CodecError> {
        if self.remaining() < n {
            return Err(CodecError::UnexpectedEof);
        }
        let start = self.pos;
        self.pos += n;
        Ok(&self.buf[start..self.pos])
    }

    pub(crate) fn read_fixed<const N: usize>(&mut self) -> Result<[u8; N], CodecError> {
        let s = self.read_exact(N)?;
        let mut out = [0u8; N];
        out.copy_from_slice(s);
        Ok(out)
    }

    pub(crate) fn read_u32(&mut self) -> Result<u32, CodecError> {
        Ok(u32::from_le_bytes(self.read_fixed()?))
    }

    pub(crate) fn read_u64(&mut self) -> Result<u64, CodecError> {
        Ok(u64::from_le_bytes(self.read_fixed()?))
    }

    pub(crate) fn read_compact(&mut self) -> Result<u64, CodecError> {
        compact::read_compact_size(self)
    }

    pub(crate) fn read_var_bytes(&mut self) -> Result<&'a [u8], CodecError> {
        let n = self.read_compact()?;
        if n > crate::MAX_MESSAGE_BYTES as u64 {
            return Err(CodecError::LengthTooLarge(n));
        }
        self.read_exact(n as usize)
    }
}
