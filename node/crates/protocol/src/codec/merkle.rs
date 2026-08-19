//! Bitcoin-style merkle root over 32-byte txids.

use gigachain_crypto::hash256;

/// Hash256 pairs, duplicating the last hash when the layer is odd.
/// One leaf is returned as-is. Zero leaves yield 32 zero bytes (blocks always
/// have a coinbase, so this is only a codec convenience).
pub fn merkle_root(txids: &[[u8; 32]]) -> [u8; 32] {
    if txids.is_empty() {
        return [0u8; 32];
    }
    let mut layer: Vec<[u8; 32]> = txids.to_vec();
    while layer.len() > 1 {
        if layer.len() % 2 == 1 {
            layer.push(*layer.last().expect("non-empty"));
        }
        let mut next = Vec::with_capacity(layer.len() / 2);
        for pair in layer.chunks_exact(2) {
            let mut cat = [0u8; 64];
            cat[..32].copy_from_slice(&pair[0]);
            cat[32..].copy_from_slice(&pair[1]);
            next.push(hash256(&cat));
        }
        layer = next;
    }
    layer[0]
}

#[cfg(test)]
mod tests {
    use super::*;
    use gigachain_crypto::hash256;

    #[test]
    fn empty_is_zeros() {
        assert_eq!(merkle_root(&[]), [0u8; 32]);
    }

    #[test]
    fn single_is_identity() {
        let id = [0x11u8; 32];
        assert_eq!(merkle_root(&[id]), id);
    }

    #[test]
    fn two_leaves_hash256_concat() {
        let a = [0x11u8; 32];
        let b = [0x22u8; 32];
        let mut cat = [0u8; 64];
        cat[..32].copy_from_slice(&a);
        cat[32..].copy_from_slice(&b);
        assert_eq!(merkle_root(&[a, b]), hash256(&cat));
        assert_eq!(
            merkle_root(&[a, b]),
            hex_arr("1140b574afee3cb89a4db3dc8037acfa856f5112e68a954e3ca0a908082c98ba")
        );
    }

    #[test]
    fn odd_count_duplicates_last() {
        let a = [0x11u8; 32];
        let b = [0x22u8; 32];
        let c = [0x33u8; 32];
        let left = {
            let mut cat = [0u8; 64];
            cat[..32].copy_from_slice(&a);
            cat[32..].copy_from_slice(&b);
            hash256(&cat)
        };
        let right = {
            let mut cat = [0u8; 64];
            cat[..32].copy_from_slice(&c);
            cat[32..].copy_from_slice(&c);
            hash256(&cat)
        };
        let mut top = [0u8; 64];
        top[..32].copy_from_slice(&left);
        top[32..].copy_from_slice(&right);
        assert_eq!(merkle_root(&[a, b, c]), hash256(&top));
        assert_eq!(
            merkle_root(&[a, b, c]),
            hex_arr("cacd895c5e82f37a37b6f4923c214ca6089e5f7b075b9fca7e11e782a0f3f5e6")
        );
    }

    fn hex_arr(s: &str) -> [u8; 32] {
        let v = hex::decode(s).unwrap();
        let mut a = [0u8; 32];
        a.copy_from_slice(&v);
        a
    }
}
