//! The addresses no official page may reach: this computer and the network it is in. WebKit goes there
//! directly, past a proxy, and what listens there trusts its neighbours.

/// Hosts of this computer and its network, as WebKit's block lists understand them: neither `|` nor `{2}`.
/// Numbers are written out by then, whatever way the page wrote them.
const OWN_NETWORK: &[&str] = &[
    r"localhost[:/]",
    r"[^/:@]*\.localhost[:/]",
    r"[^/:@]*\.local[:/]",
    r"[^/:.@]+[:/]", // a name without a dot is one of the local network
    r"0\.0\.0\.0[:/]",
    r"127\.[0-9.]+[:/]",
    r"10\.[0-9]+\.[0-9]+\.[0-9]+[:/]",
    r"172\.1[6-9]\.[0-9]+\.[0-9]+[:/]",
    r"172\.2[0-9]\.[0-9]+\.[0-9]+[:/]",
    r"172\.3[01]\.[0-9]+\.[0-9]+[:/]",
    r"192\.168\.[0-9]+\.[0-9]+[:/]",
    r"169\.254\.[0-9]+\.[0-9]+[:/]",
    r"\[", // any IPv6 address written as a number: no site needs one
];

/// A block list in WebKit's format (WKContentRuleList, WebKitUserContentFilter).
pub fn block_list() -> String {
    let rules: Vec<_> = OWN_NETWORK
        .iter()
        .map(|host| {
            serde_json::json!({
                "trigger": { "url-filter": format!("^[a-z]+://([^/@]*@)?{host}") },
                "action": { "type": "block" },
            })
        })
        .collect();
    serde_json::Value::from(rules).to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_rule_is_one_webkit_understands() {
        let rules: Vec<serde_json::Value> = serde_json::from_str(&block_list()).unwrap();
        assert_eq!(rules.len(), OWN_NETWORK.len());
        for rule in rules {
            let filter = rule["trigger"]["url-filter"].as_str().unwrap().to_owned();
            assert!(!filter.contains('|') && !filter.contains('{'), "{filter}");
            assert_eq!(rule["action"]["type"], "block");
        }
    }
}
