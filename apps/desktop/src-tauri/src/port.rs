//! Where the bundled server listens. The same port at every start: other apps are given the gateway's address, and
//! to the web view another port is another site, where nothing is remembered.
//!
//! The first start looks for a free one and `desktop.json` keeps it. Not 8736, the port of a server of ours in
//! Docker on the same computer. The port after it is for the same network (`modules/gateway/listener.py`).

use std::io;
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::time::{Duration, Instant};

use crate::server;

const PORTS: std::ops::RangeInclusive<u16> = 18736..=18796;
/// The server of an app that was just closed takes a moment to end.
const OURS_ENDS_WITHIN: Duration = Duration::from_secs(20);
const OTHERS_END_WITHIN: Duration = Duration::from_secs(2);

/// The one from last time, or another when somebody else has it by now.
pub fn choose(kept: Option<u16>) -> io::Result<u16> {
    if let Some(port) = kept {
        if becomes_free(port) {
            return Ok(port);
        }
        eprintln!("[shell] port {port} is taken by another program: the gateway has a new address");
    }
    PORTS
        .step_by(2)
        .find(|port| is_free(*port) && is_free(port + 1))
        .map_or_else(any, Ok)
}

fn becomes_free(port: u16) -> bool {
    let begun = Instant::now();
    loop {
        if is_free(port) {
            return true;
        }
        let patience = if server::healthy(port) {
            OURS_ENDS_WITHIN
        } else {
            OTHERS_END_WITHIN
        };
        if begun.elapsed() > patience {
            return false;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
}

/// Nobody answers there and it can be opened. Both: a program that listens on every address of the computer does
/// not keep macOS from opening the same port on this one.
fn is_free(port: u16) -> bool {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_err() && TcpListener::bind(address).is_ok()
}

fn any() -> io::Result<u16> {
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_port_is_kept_until_somebody_else_has_it() {
        let first = any().unwrap();
        assert_eq!(choose(Some(first)).unwrap(), first);

        let theirs = TcpListener::bind((Ipv4Addr::LOCALHOST, first)).unwrap();
        let another = choose(Some(first)).unwrap();
        assert_ne!(another, first);
        assert!(PORTS.contains(&another) || another > *PORTS.end());
        drop(theirs);
    }

    #[test]
    fn a_program_on_every_address_has_the_port_too() {
        let theirs = TcpListener::bind((Ipv4Addr::UNSPECIFIED, 0)).unwrap();
        assert!(!is_free(theirs.local_addr().unwrap().port()));
    }
}
