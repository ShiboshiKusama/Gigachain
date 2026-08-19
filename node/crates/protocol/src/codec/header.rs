//! 80-byte block header. PoW hash function is not wired here (no RandomX).

use super::{CodecError, Cursor};

/// Serialized header length: 4 + 32 + 32 + 4 + 4 + 4.
pub const HEADER_BYTES: usize = 80;

/// Binary header. `extra_nonce_root` is not a field yet; see module docs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BlockHeader {
    pub version: u32,
    pub prev_hash: [u8; 32],
    pub merkle_root: [u8; 32],
    pub timestamp: u32,
    pub n_bits: u32,
    pub nonce: u32,
}

impl BlockHeader {
    pub fn encode(&self) -> [u8; HEADER_BYTES] {
        let mut out = [0u8; HEADER_BYTES];
        out[0..4].copy_from_slice(&self.version.to_le_bytes());
        out[4..36].copy_from_slice(&self.prev_hash);
        out[36..68].copy_from_slice(&self.merkle_root);
        out[68..72].copy_from_slice(&self.timestamp.to_le_bytes());
        out[72..76].copy_from_slice(&self.n_bits.to_le_bytes());
        out[76..80].copy_from_slice(&self.nonce.to_le_bytes());
        out
    }

    pub fn decode(bytes: &[u8]) -> Result<Self, CodecError> {
        if bytes.len() != HEADER_BYTES {
            return Err(CodecError::BadHeaderLength(bytes.len()));
        }
        let mut c = Cursor::new(bytes);
        let header = Self {
            version: c.read_u32()?,
            prev_hash: c.read_fixed()?,
            merkle_root: c.read_fixed()?,
            timestamp: c.read_u32()?,
            n_bits: c.read_u32()?,
            nonce: c.read_u32()?,
        };
        c.finish()?;
        Ok(header)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn h(s: &str) -> Vec<u8> {
        hex::decode(s.replace(' ', "")).unwrap()
    }

    /// version=1, prev=0, merkle=0xab*32, time=0x12345678, nBits=0x1d00ffff, nonce=42
    const HANDCRAFTED: &str = "\
        01000000\
        0000000000000000000000000000000000000000000000000000000000000000\
        abababababababababababababababababababababababababababababababab\
        78563412\
        ffff001d\
        2a000000";

    fn sample() -> BlockHeader {
        BlockHeader {
            version: 1,
            prev_hash: [0u8; 32],
            merkle_root: [0xab; 32],
            timestamp: 0x1234_5678,
            n_bits: 0x1d00_ffff,
            nonce: 42,
        }
    }

    #[test]
    fn encode_matches_handcrafted_bytes() {
        let raw = h(HANDCRAFTED);
        assert_eq!(raw.len(), HEADER_BYTES);
        assert_eq!(sample().encode().as_slice(), raw.as_slice());
    }

    #[test]
    fn field_offsets() {
        let b = sample().encode();
        assert_eq!(&b[0..4], &[1, 0, 0, 0]);
        assert_eq!(&b[4..36], &[0u8; 32]);
        assert_eq!(&b[36..68], &[0xab; 32]);
        assert_eq!(&b[68..72], &0x1234_5678u32.to_le_bytes());
        assert_eq!(&b[72..76], &0x1d00_ffffu32.to_le_bytes());
        assert_eq!(&b[76..80], &42u32.to_le_bytes());
    }

    #[test]
    fn decode_roundtrip() {
        let raw = h(HANDCRAFTED);
        assert_eq!(BlockHeader::decode(&raw).unwrap(), sample());
    }

    #[test]
    fn rejects_wrong_length() {
        assert_eq!(
            BlockHeader::decode(&[0u8; 79]),
            Err(CodecError::BadHeaderLength(79))
        );
        assert_eq!(
            BlockHeader::decode(&[0u8; 81]),
            Err(CodecError::BadHeaderLength(81))
        );
    }
}
