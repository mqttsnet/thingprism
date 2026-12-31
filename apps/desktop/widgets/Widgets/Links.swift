import Foundation

/// Where a click leads. The app takes them as untrusted text (`src-tauri/src/links.rs`): a page of these names, an ID.
enum Page: String {
  case overview, accounts, usage, pools, work

  func link(account: String? = nil) -> URL {
    var link = URLComponents()
    link.scheme = "thingprism"
    link.host = "open"
    link.queryItems = [URLQueryItem(name: "page", value: rawValue)] + (account.map { [URLQueryItem(name: "account", value: $0)] } ?? [])
    return link.url!
  }
}
