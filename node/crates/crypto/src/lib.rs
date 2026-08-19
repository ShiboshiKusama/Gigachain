//! Production crypto surface. Consensus verification must go through here.

use ripemd::Ripemd160;
use secp256k1::ecdsa::Signature;
use secp256k1::{Message, PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

#[derive(Debug, thiserror::Error)]
pub enum CryptoError {
    #[error("secp256k1: {0}")]
    Secp(#[from] secp256k1::Error),
}

pub fn sha256(data: &[u8]) -> [u8; 32] {
    Sha256::digest(data).into()
}

pub fn hash256(data: &[u8]) -> [u8; 32] {
    sha256(&sha256(data))
}

pub fn hash160(data: &[u8]) -> [u8; 20] {
    let mid = sha256(data);
    let out = Ripemd160::digest(mid);
    let mut h = [0u8; 20];
    h.copy_from_slice(&out);
    h
}

pub fn p2pkh_keyhash(compressed_pubkey: &[u8; 33]) -> [u8; 20] {
    hash160(compressed_pubkey)
}

pub fn verify_ecdsa(msg32: &[u8; 32], sig_der: &[u8], pubkey: &[u8]) -> Result<bool, CryptoError> {
    let secp = Secp256k1::verification_only();
    let msg = Message::from_digest_slice(msg32)?;
    let pk = PublicKey::from_slice(pubkey)?;
    let sig = Signature::from_der(sig_der)?;
    Ok(secp.verify_ecdsa(&msg, &sig, &pk).is_ok())
}

pub fn sign_ecdsa(msg32: &[u8; 32], secret: &[u8; 32]) -> Result<Vec<u8>, CryptoError> {
    let secp = Secp256k1::signing_only();
    let sk = SecretKey::from_slice(secret)?;
    let msg = Message::from_digest_slice(msg32)?;
    Ok(secp.sign_ecdsa(&msg, &sk).serialize_der().to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;
    use secp256k1::{PublicKey, Secp256k1, SecretKey};

    #[test]
    fn sign_and_verify() {
        let secp = Secp256k1::new();
        let sk = SecretKey::from_slice(&[1u8; 32]).unwrap();
        let pk = PublicKey::from_secret_key(&secp, &sk);
        let msg = hash256(b"gigachain");
        let sig = sign_ecdsa(&msg, &[1u8; 32]).unwrap();
        assert!(verify_ecdsa(&msg, &sig, &pk.serialize()).unwrap());
    }
}
