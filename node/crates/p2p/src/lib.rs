//! Versioned binary messages. JSON one-shot TCP from the prototype does not ship.

mod frame;
mod ibd;
mod msg;

pub use frame::{checksum, Frame, FrameError, FRAME_PREFIX};
pub use ibd::{Ibd, IbdState};
pub use msg::{
    decode_block, encode_block, GetHeaders, HeadersMsg, Inv, InvVect, MsgError, INV_BLOCK, INV_TX,
    MAX_HEADERS, MAX_INV,
};

use gigachain_protocol::{Network, MAX_MESSAGE_BYTES};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u32)]
pub enum Command {
    Version = 1,
    Verack = 2,
    Ping = 3,
    Pong = 4,
    GetHeaders = 5,
    Headers = 6,
    GetData = 7,
    Block = 8,
    Tx = 9,
    Inv = 10,
    Addr = 11,
    GetAddr = 12,
}

impl Command {
    pub fn from_u32(n: u32) -> Option<Self> {
        Some(match n {
            1 => Self::Version,
            2 => Self::Verack,
            3 => Self::Ping,
            4 => Self::Pong,
            5 => Self::GetHeaders,
            6 => Self::Headers,
            7 => Self::GetData,
            8 => Self::Block,
            9 => Self::Tx,
            10 => Self::Inv,
            11 => Self::Addr,
            12 => Self::GetAddr,
            _ => return None,
        })
    }
}

pub fn payload_ok(len: usize) -> bool {
    len <= MAX_MESSAGE_BYTES
}

pub fn magic_ok(network: Network, magic: [u8; 4]) -> bool {
    network.magic() == magic
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mainnet_magic_is_not_bitcoin() {
        assert_ne!(Network::Mainnet.magic(), [0xf9, 0xbe, 0xb4, 0xd9]);
        assert!(payload_ok(1024));
        assert!(!payload_ok(MAX_MESSAGE_BYTES + 1));
        assert!(Command::from_u32(5) == Some(Command::GetHeaders));
        assert!(Command::from_u32(99).is_none());
    }
}
