//! Headers-first IBD. Ask for headers, then getdata for missing block bodies.
//! Never request or accept a full-chain dump.

use gigachain_consensus::{header_hash, MemoryChain};
use gigachain_protocol::Block;

use crate::msg::{GetHeaders, HeadersMsg, Inv, InvVect, INV_BLOCK};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum IbdState {
    WaitHeaders,
    WaitBlocks { needed: Vec<[u8; 32]> },
    Synced,
}

pub struct Ibd {
    pub state: IbdState,
}

impl Default for Ibd {
    fn default() -> Self {
        Self {
            state: IbdState::WaitHeaders,
        }
    }
}

impl Ibd {
    pub fn start_getheaders(chain: &MemoryChain) -> GetHeaders {
        GetHeaders {
            locator: chain.locator(),
            stop: [0u8; 32],
        }
    }

    /// Record announced headers. Returns getdata for bodies we do not have.
    /// Headers are *not* connected here — the caller validates prev-hash linkage
    /// and may insert after PoW checks. This helper only schedules block fetch
    /// for headers that already sit on `chain` or are listed in `headers`.
    pub fn on_headers(&mut self, chain: &MemoryChain, msg: &HeadersMsg) -> Inv {
        let mut needed = Vec::new();
        for header in &msg.headers {
            let hash = header_hash(header);
            if !chain.has_block(&hash) {
                needed.push(hash);
            }
        }
        if needed.is_empty() {
            self.state = IbdState::Synced;
            Inv { items: vec![] }
        } else {
            self.state = IbdState::WaitBlocks {
                needed: needed.clone(),
            };
            Inv {
                items: needed
                    .into_iter()
                    .map(|hash| InvVect {
                        kind: INV_BLOCK,
                        hash,
                    })
                    .collect(),
            }
        }
    }

    pub fn on_block(&mut self, hash: [u8; 32]) {
        if let IbdState::WaitBlocks { needed } = &mut self.state {
            needed.retain(|h| *h != hash);
            if needed.is_empty() {
                self.state = IbdState::WaitHeaders;
            }
        }
    }

    pub fn serve_headers(chain: &MemoryChain, req: &GetHeaders) -> HeadersMsg {
        HeadersMsg {
            headers: chain.headers_after(&req.locator, &req.stop, crate::msg::MAX_HEADERS),
        }
    }

    pub fn serve_block<'a>(chain: &'a MemoryChain, hash: &[u8; 32]) -> Option<&'a Block> {
        chain.get_block(hash)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use gigachain_consensus::{MemoryChain, PowMode, REGTEST_NBITS};
    use gigachain_protocol::{
        encode_bip34_height, merkle_root, subsidy, Block, BlockHeader, Transaction, TxIn, TxOut,
        COINBASE_PREV_TXID, COINBASE_VOUT, SEQUENCE_FINAL, TX_VERSION_1,
    };

    fn cb(height: u32) -> Transaction {
        Transaction {
            version: TX_VERSION_1,
            inputs: vec![TxIn {
                prev_txid: COINBASE_PREV_TXID,
                vout: COINBASE_VOUT,
                script_sig: encode_bip34_height(height),
                sequence: SEQUENCE_FINAL,
            }],
            outputs: vec![TxOut {
                value: if height == 0 { 0 } else { subsidy(height) },
                script_pk: if height == 0 { vec![] } else { vec![0x11; 20] },
            }],
            data: vec![],
            locktime: 0,
        }
    }

    fn blk(prev: [u8; 32], height: u32) -> Block {
        let tx = cb(height);
        Block {
            header: BlockHeader {
                version: 1,
                prev_hash: prev,
                merkle_root: merkle_root(&[tx.txid()]),
                timestamp: 10 + height,
                n_bits: REGTEST_NBITS,
                nonce: 0,
            },
            txs: vec![tx],
        }
    }

    #[test]
    fn headers_first_then_getdata() {
        let mut server = MemoryChain::new(PowMode::None);
        server.connect(blk([0u8; 32], 0)).unwrap();
        for h in 1..=3u32 {
            let b = blk(server.tip_hash().unwrap(), h);
            server.connect(b).unwrap();
        }

        let client = MemoryChain::new(PowMode::None);
        let mut ibd = Ibd::default();
        let req = Ibd::start_getheaders(&client);
        let headers = Ibd::serve_headers(&server, &req);
        assert_eq!(headers.headers.len(), 4); // genesis + 3, client empty locator → from 0

        let inv = ibd.on_headers(&client, &headers);
        assert_eq!(inv.items.len(), 4);
        assert!(inv.items.iter().all(|i| i.kind == INV_BLOCK));
        match ibd.state {
            IbdState::WaitBlocks { ref needed } => assert_eq!(needed.len(), 4),
            _ => panic!("expected wait blocks"),
        }
    }

    #[test]
    fn incremental_from_locator() {
        let mut server = MemoryChain::new(PowMode::None);
        server.connect(blk([0u8; 32], 0)).unwrap();
        for h in 1..=4u32 {
            server.connect(blk(server.tip_hash().unwrap(), h)).unwrap();
        }
        let mut client = MemoryChain::new(PowMode::None);
        client.connect(blk([0u8; 32], 0)).unwrap();
        client
            .connect(blk(client.tip_hash().unwrap(), 1))
            .unwrap();
        let req = Ibd::start_getheaders(&client);
        let headers = Ibd::serve_headers(&server, &req);
        assert_eq!(headers.headers.len(), 3); // 2,3,4
    }
}
