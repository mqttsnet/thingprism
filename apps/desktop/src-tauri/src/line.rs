//! The private line to the server this app started.
//!
//! The shell makes up a secret at every start and gives it to the server in its environment. With it
//! the shell asks for what the web UI must not see: a page's relay and its password. Everything stays
//! on this computer, one short request at a time, so plain HTTP over a socket is enough.

use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::time::Duration;

use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};

/// The variable the server reads its half of the secret from.
pub const TOKEN_ENV: &str = "THINGPRISM_SHELL_TOKEN";
const TIMEOUT: Duration = Duration::from_secs(20);

/// Why the server said no, as it says it to the pages, which have the words for it in both languages.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Refusal {
    pub code: String,
    #[serde(rename(deserialize = "message"))]
    pub text: String,
    #[serde(default)]
    pub params: serde_json::Map<String, serde_json::Value>,
}

#[derive(Debug, PartialEq)]
pub enum Trouble {
    Refused(Refusal),
    /// No answer, or none that makes sense. For the log.
    Broken(String),
}

impl std::fmt::Display for Trouble {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Trouble::Refused(refusal) => write!(f, "{} ({})", refusal.text, refusal.code),
            Trouble::Broken(what) => f.write_str(what),
        }
    }
}

fn broken(error: impl std::fmt::Display) -> Trouble {
    Trouble::Broken(error.to_string())
}

#[derive(Clone)]
pub struct Line {
    port: u16,
    token: String,
}

impl Line {
    pub fn new(port: u16) -> Result<Self, String> {
        let mut bytes = [0u8; 32];
        getrandom::fill(&mut bytes).map_err(|error| format!("no random numbers: {error}"))?;
        let token = bytes.iter().map(|byte| format!("{byte:02x}")).collect();
        Ok(Self { port, token })
    }

    pub fn token(&self) -> &str {
        &self.token
    }

    pub fn get<T: DeserializeOwned>(&self, path: &str) -> Result<T, Trouble> {
        let body = self.request("GET", path, None)?;
        serde_json::from_slice(&body).map_err(|error| broken(format!("unexpected answer to {path}: {error}")))
    }

    pub fn post(&self, path: &str, body: &impl Serialize) -> Result<(), Trouble> {
        let body = serde_json::to_vec(body).map_err(broken)?;
        self.request("POST", path, Some(&body)).map(|_| ())
    }

    /// None: the server had nothing to say.
    pub fn ask<T: DeserializeOwned>(&self, path: &str, body: &impl Serialize) -> Result<Option<T>, Trouble> {
        let body = serde_json::to_vec(body).map_err(broken)?;
        let said = self.request("POST", path, Some(&body))?;
        if said.is_empty() {
            return Ok(None);
        }
        serde_json::from_slice(&said)
            .map(Some)
            .map_err(|error| broken(format!("unexpected answer to {path}: {error}")))
    }

    pub fn delete(&self, path: &str) -> Result<(), Trouble> {
        self.request("DELETE", path, None).map(|_| ())
    }

    fn request(&self, method: &str, path: &str, body: Option<&[u8]>) -> Result<Vec<u8>, Trouble> {
        let address = SocketAddr::from((Ipv4Addr::LOCALHOST, self.port));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(2)).map_err(broken)?;
        let _ = stream.set_read_timeout(Some(TIMEOUT));
        let body = body.unwrap_or_default();
        let head = format!(
            "{method} /api/shell{path} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nX-Shell-Token: {}\r\n\
             Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            self.port,
            self.token,
            body.len()
        );
        stream.write_all(head.as_bytes()).map_err(broken)?;
        stream.write_all(body).map_err(broken)?;
        let mut answer = Vec::new();
        stream.read_to_end(&mut answer).map_err(broken)?;
        parse(&answer)
    }
}

/// The body of an answer, or what the server said was wrong.
fn parse(answer: &[u8]) -> Result<Vec<u8>, Trouble> {
    let end = answer
        .windows(4)
        .position(|four| four == b"\r\n\r\n")
        .ok_or_else(|| broken("the server's answer broke off"))?;
    let head = String::from_utf8_lossy(&answer[..end]);
    let status: u16 = head
        .split(' ')
        .nth(1)
        .and_then(|code| code.parse().ok())
        .ok_or_else(|| broken("the server's answer has no status"))?;
    let body = answer[end + 4..].to_vec();
    if (200..300).contains(&status) {
        return Ok(body);
    }
    #[derive(Deserialize)]
    struct Said {
        error: Refusal,
    }
    Err(match serde_json::from_slice::<Said>(&body) {
        Ok(said) => Trouble::Refused(said.error),
        Err(_) => Trouble::Broken(format!("the server answered {status}")),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_answer_is_its_body_or_its_message() {
        let good = b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\n{}";
        assert_eq!(parse(good).unwrap(), b"{}");
        let bad = "HTTP/1.1 409 Conflict\r\n\r\n{\"error\":{\"code\":\"x\",\"message\":\"代理断开了\"}}";
        let Err(Trouble::Refused(refusal)) = parse(bad.as_bytes()) else {
            panic!("a refusal keeps its code")
        };
        assert_eq!((refusal.code.as_str(), refusal.text.as_str()), ("x", "代理断开了"));
        assert!(refusal.params.is_empty());
        // As a page reads it.
        assert!(serde_json::to_value(&refusal).unwrap()["text"].is_string());
        for nonsense in ["HTTP/1.1 500 X\r\n\r\noops", "HTTP/1.1 200", ""] {
            assert!(
                matches!(parse(nonsense.as_bytes()), Err(Trouble::Broken(_))),
                "{nonsense}"
            );
        }
    }

    #[test]
    fn every_start_has_another_secret() {
        let (one, two) = (Line::new(1).unwrap(), Line::new(1).unwrap());
        assert_eq!(one.token().len(), 64);
        assert_ne!(one.token(), two.token());
    }
}
