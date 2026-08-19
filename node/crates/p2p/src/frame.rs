//! `magic[4] || command_u32_le || length_u32_le || checksum[4] || payload`
//! Checksum is hash256(payload)[0..4]. No GET_CHAIN.

use gigachain_crypto::hash256;
use gigachain_protocol::{Network, MAX_MESSAGE_BYTES};
use thiserror::Error;

use crate::Command;

pub const FRAME_PREFIX: usize = 4 + 4 + 4 + 4;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum FrameError {
    #[error("truncated frame")]
    Truncated,
    #[error("wrong magic")]
    BadMagic,
    #[error("payload {0} exceeds MAX_MESSAGE_BYTES")]
    TooLarge(usize),
    #[error("checksum mismatch")]
    BadChecksum,
    #[error("unknown command {0}")]
    UnknownCommand(u32),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    pub magic: [u8; 4],
    pub command: Command,
    pub payload: Vec<u8>,
}

impl Frame {
    pub fn new(network: Network, command: Command, payload: Vec<u8>) -> Result<Self, FrameError> {
        if payload.len() > MAX_MESSAGE_BYTES {
            return Err(FrameError::TooLarge(payload.len()));
        }
        Ok(Self {
            magic: network.magic(),
            command,
            payload,
        })
    }

    pub fn encode(&self) -> Vec<u8> {
        let mut out = Vec::with_capacity(FRAME_PREFIX + self.payload.len());
        out.extend_from_slice(&self.magic);
        out.extend_from_slice(&(self.command as u32).to_le_bytes());
        out.extend_from_slice(&(self.payload.len() as u32).to_le_bytes());
        out.extend_from_slice(&checksum(&self.payload));
        out.extend_from_slice(&self.payload);
        out
    }

    pub fn decode(network: Network, bytes: &[u8]) -> Result<Self, FrameError> {
        if bytes.len() < FRAME_PREFIX {
            return Err(FrameError::Truncated);
        }
        let magic: [u8; 4] = bytes[0..4].try_into().unwrap();
        if magic != network.magic() {
            return Err(FrameError::BadMagic);
        }
        let cmd = u32::from_le_bytes(bytes[4..8].try_into().unwrap());
        let command = Command::from_u32(cmd).ok_or(FrameError::UnknownCommand(cmd))?;
        let len = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
        if len > MAX_MESSAGE_BYTES {
            return Err(FrameError::TooLarge(len));
        }
        if bytes.len() != FRAME_PREFIX + len {
            return Err(FrameError::Truncated);
        }
        let sum: [u8; 4] = bytes[12..16].try_into().unwrap();
        let payload = bytes[16..].to_vec();
        if sum != checksum(&payload) {
            return Err(FrameError::BadChecksum);
        }
        Ok(Self {
            magic,
            command,
            payload,
        })
    }
}

pub fn checksum(payload: &[u8]) -> [u8; 4] {
    let h = hash256(payload);
    [h[0], h[1], h[2], h[3]]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn roundtrip() {
        let f = Frame::new(Network::Regtest, Command::Ping, b"hi".to_vec()).unwrap();
        let raw = f.encode();
        assert_eq!(raw.len(), FRAME_PREFIX + 2);
        assert_eq!(Frame::decode(Network::Regtest, &raw).unwrap(), f);
    }

    #[test]
    fn rejects_mainnet_magic_on_regtest() {
        let f = Frame::new(Network::Mainnet, Command::Ping, vec![]).unwrap();
        assert_eq!(
            Frame::decode(Network::Regtest, &f.encode()),
            Err(FrameError::BadMagic)
        );
    }

    #[test]
    fn rejects_checksum_tamper() {
        let f = Frame::new(Network::Regtest, Command::Pong, vec![1, 2, 3]).unwrap();
        let mut raw = f.encode();
        let last = raw.len() - 1;
        raw[last] ^= 0xff;
        assert_eq!(
            Frame::decode(Network::Regtest, &raw),
            Err(FrameError::BadChecksum)
        );
    }
}
