//! Binary payloads for headers-first sync. There is no GET_CHAIN.

use gigachain_protocol::{
    decode_compact_size, encode_compact_size, Block, BlockHeader, HEADER_BYTES,
};
use thiserror::Error;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum MsgError {
    #[error("truncated message")]
    Truncated,
    #[error("trailing bytes")]
    Trailing,
    #[error("too many items")]
    TooMany,
    #[error("bad block payload")]
    BadBlock,
}

pub const INV_TX: u32 = 1;
pub const INV_BLOCK: u32 = 2;
pub const MAX_HEADERS: usize = 2000;
pub const MAX_INV: usize = 50000;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GetHeaders {
    pub locator: Vec<[u8; 32]>,
    pub stop: [u8; 32],
}

impl GetHeaders {
    pub fn encode(&self) -> Vec<u8> {
        let mut out = encode_compact_size(self.locator.len() as u64);
        for h in &self.locator {
            out.extend_from_slice(h);
        }
        out.extend_from_slice(&self.stop);
        out
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, MsgError> {
        let (n, mut rest) = read_compact(bytes)?;
        if n > MAX_HEADERS as u64 {
            return Err(MsgError::TooMany);
        }
        let mut locator = Vec::with_capacity(n as usize);
        for _ in 0..n {
            if rest.len() < 32 {
                return Err(MsgError::Truncated);
            }
            let mut h = [0u8; 32];
            h.copy_from_slice(&rest[..32]);
            locator.push(h);
            rest = &rest[32..];
        }
        if rest.len() != 32 {
            return Err(if rest.len() < 32 {
                MsgError::Truncated
            } else {
                MsgError::Trailing
            });
        }
        let mut stop = [0u8; 32];
        stop.copy_from_slice(rest);
        Ok(Self { locator, stop })
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct HeadersMsg {
    pub headers: Vec<BlockHeader>,
}

impl HeadersMsg {
    pub fn encode(&self) -> Result<Vec<u8>, MsgError> {
        if self.headers.len() > MAX_HEADERS {
            return Err(MsgError::TooMany);
        }
        let mut out = encode_compact_size(self.headers.len() as u64);
        for h in &self.headers {
            out.extend_from_slice(&h.encode());
        }
        Ok(out)
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, MsgError> {
        let (n, mut rest) = read_compact(bytes)?;
        if n > MAX_HEADERS as u64 {
            return Err(MsgError::TooMany);
        }
        let mut headers = Vec::with_capacity(n as usize);
        for _ in 0..n {
            if rest.len() < HEADER_BYTES {
                return Err(MsgError::Truncated);
            }
            let h = BlockHeader::decode(&rest[..HEADER_BYTES]).map_err(|_| MsgError::Truncated)?;
            headers.push(h);
            rest = &rest[HEADER_BYTES..];
        }
        if !rest.is_empty() {
            return Err(MsgError::Trailing);
        }
        Ok(Self { headers })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct InvVect {
    pub kind: u32,
    pub hash: [u8; 32],
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Inv {
    pub items: Vec<InvVect>,
}

impl Inv {
    pub fn encode(&self) -> Result<Vec<u8>, MsgError> {
        if self.items.len() > MAX_INV {
            return Err(MsgError::TooMany);
        }
        let mut out = encode_compact_size(self.items.len() as u64);
        for it in &self.items {
            out.extend_from_slice(&it.kind.to_le_bytes());
            out.extend_from_slice(&it.hash);
        }
        Ok(out)
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, MsgError> {
        let (n, mut rest) = read_compact(bytes)?;
        if n > MAX_INV as u64 {
            return Err(MsgError::TooMany);
        }
        let mut items = Vec::with_capacity(n as usize);
        for _ in 0..n {
            if rest.len() < 36 {
                return Err(MsgError::Truncated);
            }
            let kind = u32::from_le_bytes(rest[..4].try_into().unwrap());
            let mut hash = [0u8; 32];
            hash.copy_from_slice(&rest[4..36]);
            items.push(InvVect { kind, hash });
            rest = &rest[36..];
        }
        if !rest.is_empty() {
            return Err(MsgError::Trailing);
        }
        Ok(Self { items })
    }
}

pub fn encode_block(block: &Block) -> Result<Vec<u8>, MsgError> {
    block.encode().map_err(|_| MsgError::BadBlock)
}

pub fn decode_block(bytes: &[u8]) -> Result<Block, MsgError> {
    Block::decode(bytes).map_err(|_| MsgError::BadBlock)
}

fn read_compact(bytes: &[u8]) -> Result<(u64, &[u8]), MsgError> {
    let (n, prefix) = decode_compact_size(bytes).map_err(|_| MsgError::Truncated)?;
    Ok((n, &bytes[prefix..]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn getheaders_roundtrip() {
        let m = GetHeaders {
            locator: vec![[1u8; 32], [2u8; 32]],
            stop: [9u8; 32],
        };
        assert_eq!(GetHeaders::decode(&m.encode()).unwrap(), m);
    }

    #[test]
    fn headers_roundtrip() {
        let h = BlockHeader {
            version: 1,
            prev_hash: [0u8; 32],
            merkle_root: [3u8; 32],
            timestamp: 7,
            n_bits: 0x207f_ffff,
            nonce: 1,
        };
        let m = HeadersMsg { headers: vec![h] };
        assert_eq!(HeadersMsg::decode(&m.encode().unwrap()).unwrap(), m);
    }

    #[test]
    fn inv_roundtrip() {
        let m = Inv {
            items: vec![InvVect {
                kind: INV_BLOCK,
                hash: [0xab; 32],
            }],
        };
        assert_eq!(Inv::decode(&m.encode().unwrap()).unwrap(), m);
    }
}
