//! Where an official page may go. It is a stranger in our window.

use tauri::Url;

/// What to do with an address the page wants to open.
#[derive(Debug, PartialEq, Eq)]
pub enum Way {
    /// One of the site's own hosts, or one it signs in at.
    Here,
    /// Somebody else's: the system browser opens it.
    Outside,
    /// Not a web address at all.
    Nowhere,
}

/// `hosts` are whole names; everything below them belongs to them. `muse.ai` allows `www.muse.ai` and
/// not `evilmuse.ai`.
pub fn way(address: &str, hosts: &[String]) -> Way {
    if address == "about:blank" || address == "about:srcdoc" {
        return Way::Here;
    }
    let Ok(url) = Url::parse(address) else {
        return Way::Nowhere;
    };
    match url.scheme() {
        "https" | "http" => {}
        // Pages make these for pictures and files of their own; they lead nowhere else.
        "blob" | "data" => return Way::Here,
        "mailto" | "tel" => return Way::Outside,
        _ => return Way::Nowhere,
    }
    let Some(host) = url.host_str().map(str::to_ascii_lowercase) else {
        return Way::Nowhere;
    };
    if is_this_computer(&url) {
        return Way::Nowhere;
    }
    let ours = hosts
        .iter()
        .any(|allowed| host == *allowed || host.ends_with(&format!(".{allowed}")));
    if ours {
        Way::Here
    } else {
        Way::Outside
    }
}

/// Neither our own server nor anything else on this computer or its network is any of its business.
fn is_this_computer(url: &Url) -> bool {
    let Some(host) = url.host_str() else { return true };
    let host = host.trim_matches(['[', ']']);
    if host.eq_ignore_ascii_case("localhost") || host.to_ascii_lowercase().ends_with(".localhost") {
        return true;
    }
    match host.parse::<std::net::IpAddr>() {
        Ok(std::net::IpAddr::V4(ip)) => {
            ip.is_loopback() || ip.is_private() || ip.is_link_local() || ip.is_unspecified()
        }
        Ok(std::net::IpAddr::V6(ip)) => {
            ip.is_loopback() || ip.is_unspecified() || (ip.segments()[0] & 0xfe00) == 0xfc00
        }
        Err(_) => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn to(address: &str) -> Way {
        way(address, &["muse.ai".into(), "auth.meta.com".into()])
    }

    #[test]
    fn it_stays_on_its_hosts() {
        for address in [
            "https://muse.ai/",
            "https://www.muse.ai/x?y",
            "https://auth.meta.com/",
            "about:blank",
        ] {
            assert_eq!(to(address), Way::Here, "{address}");
        }
        for address in [
            "https://evilmuse.ai/",
            "https://muse.ai.evil.com/",
            "https://meta.com/",
            "mailto:a@b.c",
        ] {
            assert_eq!(to(address), Way::Outside, "{address}");
        }
    }

    #[test]
    fn it_never_reaches_this_computer() {
        for address in [
            "http://127.0.0.1:8736/api/accounts",
            "http://localhost:3000/",
            "http://[::1]/",
            "http://192.168.1.1/",
            "http://10.0.0.1/",
            "file:///etc/passwd",
            "tauri://localhost/",
            "thingprism://pair",
            "javascript:alert(1)",
            "not an address",
        ] {
            assert_eq!(to(address), Way::Nowhere, "{address}");
        }
    }

    #[test]
    fn a_host_in_the_list_does_not_open_this_computer() {
        assert_eq!(way("http://127.0.0.1/", &["127.0.0.1".into()]), Way::Nowhere);
    }
}
