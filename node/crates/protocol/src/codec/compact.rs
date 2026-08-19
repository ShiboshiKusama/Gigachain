//! Bitcoin CompactSize: 1/3/5/9-byte unsigned integer, canonical only.

use super::{CodecError, Cursor};

pub fn encode_compact_size(n: u64) -> Vec<u8> {
    if n < 0xfd {
        vec![n as u8]
    } else if n <= u16::MAX as u64 {
        let mut v = Vec::with_capacity(3);
        v.push(0xfd);
        v.extend_from_slice(&(n as u16).to_le_bytes());
        v
    } else if n <= u32::MAX as u64 {
        let mut v = Vec::with_capacity(5);
        v.push(0xfe);
        v.extend_from_slice(&(n as u32).to_le_bytes());
        v
    } else {
        let mut v = Vec::with_capacity(9);
        v.push(0xff);
        v.extend_from_slice(&n.to_le_bytes());
        v
    }
}

pub fn decode_compact_size(data: &[u8]) -> Result<(u64, usize), CodecError> {
    let mut c = Cursor::new(data);
    let n = read_compact_size(&mut c)?;
    Ok((n, data.len() - c.remaining()))
}

pub(crate) fn read_compact_size(c: &mut Cursor<'_>) -> Result<u64, CodecError> {
    let first = c.read_u8()?;
    match first {
        n @ 0..=0xfc => Ok(n as u64),
        0xfd => {
            let raw = c.read_fixed::<2>()?;
            let n = u16::from_le_bytes(raw) as u64;
            if n < 0xfd {
                return Err(CodecError::NonCanonicalCompactSize);
            }
            Ok(n)
        }
        0xfe => {
            let raw = c.read_fixed::<4>()?;
            let n = u32::from_le_bytes(raw) as u64;
            if n <= u16::MAX as u64 {
                return Err(CodecError::NonCanonicalCompactSize);
            }
            Ok(n)
        }
        0xff => {
            let raw = c.read_fixed::<8>()?;
            let n = u64::from_le_bytes(raw);
            if n <= u32::MAX as u64 {
                return Err(CodecError::NonCanonicalCompactSize);
            }
            Ok(n)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn h(s: &str) -> Vec<u8> {
        hex::decode(s.replace(' ', "")).unwrap()
    }

    #[test]
    fn one_byte() {
        assert_eq!(encode_compact_size(0), h("00"));
        assert_eq!(encode_compact_size(252), h("fc"));
        assert_eq!(decode_compact_size(&h("00")).unwrap(), (0, 1));
        assert_eq!(decode_compact_size(&h("fc")).unwrap(), (252, 1));
    }

    #[test]
    fn three_byte() {
        assert_eq!(encode_compact_size(253), h("fd fd 00"));
        assert_eq!(encode_compact_size(65535), h("fd ff ff"));
        assert_eq!(decode_compact_size(&h("fd fd 00")).unwrap(), (253, 3));
        assert_eq!(decode_compact_size(&h("fd ff ff")).unwrap(), (65535, 3));
    }

    #[test]
    fn five_and_nine_byte() {
        assert_eq!(encode_compact_size(65536), h("fe 00 00 01 00"));
        assert_eq!(
            encode_compact_size(u32::MAX as u64 + 1),
            h("ff 00 00 00 00 01 00 00 00")
        );
        assert_eq!(
            decode_compact_size(&h("fe 00 00 01 00")).unwrap(),
            (65536, 5)
        );
    }

    #[test]
    fn rejects_non_canonical() {
        assert_eq!(
            decode_compact_size(&h("fd fc 00")),
            Err(CodecError::NonCanonicalCompactSize)
        );
        assert_eq!(
            decode_compact_size(&h("fe ff ff 00 00")),
            Err(CodecError::NonCanonicalCompactSize)
        );
        assert_eq!(
            decode_compact_size(&h("ff ff ff ff ff 00 00 00 00")),
            Err(CodecError::NonCanonicalCompactSize)
        );
    }

    #[test]
    fn eof() {
        assert_eq!(decode_compact_size(&[]), Err(CodecError::UnexpectedEof));
        assert_eq!(
            decode_compact_size(&h("fd 01")),
            Err(CodecError::UnexpectedEof)
        );
    }
}
