use gigachain_consensus::{MemoryChain, PowMode};
use gigachain_protocol::{subsidy, Network, TARGET_BLOCK_TIME_SECS};

fn main() {
    println!("gigachaind 0.2.0 — settlement core (phase 2)");
    println!("network default: mainnet port {}", Network::Mainnet.default_port());
    println!("target block time: {TARGET_BLOCK_TIME_SECS}s");
    println!("subsidy @1: {} base units", subsidy(1));
    let chain = MemoryChain::new(PowMode::None);
    println!(
        "memory chain: height={:?} (empty until genesis)",
        chain.height()
    );
    println!("status: NOT MAINNET. constitution is draft. no listen socket yet.");
}
