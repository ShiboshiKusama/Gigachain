//! v1 P2PKH-equivalent: no script VM.
//!
//! `script_pk` is exactly 20 bytes: HASH160(compressed pubkey).
//! `script_sig` is `compact(sig) || sig || 33-byte compressed pubkey`.
//! Empty `script_pk` is unspendable (genesis coinbase).

use super::{encode_compact_size, CodecError, Cursor};

pub const KEYHASH_LEN: usize = 20;
pub const COMPRESSED_PUBKEY_LEN: usize = 33;

pub fn p2pkh_script_pk(keyhash: &[u8; KEYHASH_LEN]) -> Vec<u8> {
    keyhash.to_vec()
}

pub fn parse_p2pkh_script_pk(script_pk: &[u8]) -> Result<[u8; KEYHASH_LEN], CodecError> {
    if script_pk.len() != KEYHASH_LEN {
        return Err(CodecError::BadScript);
    }
    let mut out = [0u8; KEYHASH_LEN];
    out.copy_from_slice(script_pk);
    Ok(out)
}

pub fn is_unspendable(script_pk: &[u8]) -> bool {
    script_pk.is_empty()
}

pub fn encode_p2pkh_script_sig(sig_der: &[u8], pubkey: &[u8; COMPRESSED_PUBKEY_LEN]) -> Vec<u8> {
    let mut out = encode_compact_size(sig_der.len() as u64);
    out.extend_from_slice(sig_der);
    out.extend_from_slice(pubkey);
    out
}

pub fn parse_p2pkh_script_sig(
    script_sig: &[u8],
) -> Result<(Vec<u8>, [u8; COMPRESSED_PUBKEY_LEN]), CodecError> {
    let mut c = Cursor::new(script_sig);
    let sig = c.read_var_bytes()?.to_vec();
    if sig.is_empty() {
        return Err(CodecError::BadScript);
    }
    if c.remaining() != COMPRESSED_PUBKEY_LEN {
        return Err(CodecError::BadScript);
    }
    let pk = c.read_fixed::<COMPRESSED_PUBKEY_LEN>()?;
    c.finish()?;
    Ok((sig, pk))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn script_sig_roundtrip() {
        let sig = vec![0x30, 0x44, 0x02, 0x20];
        let pk = [0x02u8; 33];
        let raw = encode_p2pkh_script_sig(&sig, &pk);
        let (s2, p2) = parse_p2pkh_script_sig(&raw).unwrap();
        assert_eq!(s2, sig);
        assert_eq!(p2, pk);
    }

    #[test]
    fn empty_pk_is_unspendable() {
        assert!(is_unspendable(&[]));
        assert!(!is_unspendable(&[0u8; 20]));
        assert!(parse_p2pkh_script_pk(&[0u8; 19]).is_err());
    }
}
