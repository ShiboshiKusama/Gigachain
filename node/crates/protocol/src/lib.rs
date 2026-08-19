//! Frozen v1 constants and binary encodings. See docs/CONSTITUTION.md.

mod codec;

pub use codec::{
    decode_bip34_height, decode_compact_size, encode_bip34_height, encode_compact_size,
    encode_p2pkh_script_sig, is_unspendable, merkle_root, p2pkh_script_pk, parse_p2pkh_script_pk,
    parse_p2pkh_script_sig, Block, BlockHeader, CodecError, Transaction, TxIn, TxOut,
    COINBASE_PREV_TXID, COINBASE_VOUT, COMPRESSED_PUBKEY_LEN, HEADER_BYTES, KEYHASH_LEN,
    SEQUENCE_FINAL, TX_VERSION_1,
};

pub const COIN: u64 = 100_000_000;
pub const INITIAL_SUBSIDY: u64 = 50 * COIN;
pub const HALVING_INTERVAL: u32 = 2_102_400;
pub const TARGET_BLOCK_TIME_SECS: u64 = 60;
pub const RETARGET_INTERVAL: u32 = 2016;
pub const COINBASE_MATURITY: u32 = 100;
pub const MAX_BLOCK_BYTES: usize = 1_000_000;
pub const MAX_INSCRIPTION_BYTES: usize = 520;
pub const DUST: u64 = 546;
pub const MAX_FUTURE_SKEW_SECS: u64 = 2 * 3600;
pub const MAX_MESSAGE_BYTES: usize = 4 * 1024 * 1024;
pub const MAINNET_PORT: u16 = 9333;
pub const TESTNET_PORT: u16 = 19333;
pub const REGTEST_PORT: u16 = 19444;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Network {
    Mainnet,
    Testnet,
    Regtest,
}

impl Network {
    pub fn hrp(self) -> &'static str {
        match self {
            Network::Mainnet => "gc",
            Network::Testnet => "tg",
            Network::Regtest => "rg",
        }
    }

    pub fn default_port(self) -> u16 {
        match self {
            Network::Mainnet => MAINNET_PORT,
            Network::Testnet => TESTNET_PORT,
            Network::Regtest => REGTEST_PORT,
        }
    }

    /// Distinct 4-byte magics. Not Bitcoin/Dogecoin.
    pub fn magic(self) -> [u8; 4] {
        match self {
            Network::Mainnet => [0x47, 0x49, 0x47, 0x41], // GIGA
            Network::Testnet => [0x54, 0x47, 0x49, 0x47], // TGIG
            Network::Regtest => [0x52, 0x47, 0x49, 0x47], // RGIG
        }
    }
}

/// Subsidy in base units at height. Genesis (0) is unspendable — callers must
/// not credit this as circulating. Height 0 returns 0.
pub fn subsidy(height: u32) -> u64 {
    if height == 0 {
        return 0;
    }
    let era = height / HALVING_INTERVAL;
    if era >= 33 {
        return 0;
    }
    INITIAL_SUBSIDY >> era
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_era() {
        assert_eq!(subsidy(0), 0);
        assert_eq!(subsidy(1), INITIAL_SUBSIDY);
        assert_eq!(subsidy(HALVING_INTERVAL - 1), INITIAL_SUBSIDY);
        assert_eq!(subsidy(HALVING_INTERVAL), INITIAL_SUBSIDY / 2);
    }

    #[test]
    fn dust_and_inscription_caps() {
        assert_eq!(DUST, 546);
        assert_eq!(MAX_INSCRIPTION_BYTES, 520);
    }
}
