import Foundation

/// What the page in the main window worked out and the app wrote down for the widgets. The contract is
/// `apps/web/src/features/board/content.ts`. Whatever is missing gets a plain default and whatever is new is
/// ignored, so that a widget and an app of two versions still get along; only another `v` cannot be read.
struct Content: Decodable, Equatable {
  static let version = 1

  /// Of the interface: `zh-CN` or `en`.
  var language: String?
  /// When these facts were put together.
  var at: Date
  /// 离开时锁定: names are empty then.
  var locked = false
  /// Less than this many percent is little.
  var low = 20.0
  var accounts: [Account] = []
  /// The one used last first.
  var inUse: [String] = []
  var windows: [Window] = []
  var tokens: Tokens?
  var pools: [Pool] = []

  struct Account: Decodable, Equatable, Identifiable {
    enum State: String { case ok, low, out, signin, held, off }

    let id: String
    var name = ""
    /// The name of its icon, and what the vendor is called.
    var vendor = ""
    var vendorName = ""
    /// `#rrggbb`, as somebody gave it to the account, for light and for dark.
    var color = "#8E8E93"
    var colorDark = "#98989D"
    /// The window that uses it.
    var use: String?
    /// The one that runs out first, then the longer ones.
    var quotas: [Quota] = []
    /// What an API account still has, as text.
    var amount: String?
    var usedToday: Double?
    var state = State.ok
    /// When it can be used again.
    var backAt: Date?
  }

  struct Quota: Decodable, Equatable {
    var label = ""
    var title = ""
    var left = 0.0
    var resetsAt: Date?
  }

  struct Window: Decodable, Equatable, Identifiable {
    enum State: String { case busy, waiting, idle }

    let id: String
    var name = ""
    var vendor = ""
    var account: String?
    var state = State.idle
  }

  struct Tokens: Decodable, Equatable {
    var today = 0.0
    var minute: Double?
    var hours: [Double] = []
    var hour = 0
  }

  struct Pool: Decodable, Equatable, Identifiable {
    struct Member: Decodable, Equatable {
      let id: String
      var left: Double?
    }

    let id: String
    var name = ""
    var left: Double?
    /// The account it takes next; none: nobody can be used.
    var next: String?
    var backAt: Date?
    var members: [Member] = []
  }
}

/// What came of looking into the file.
enum Reading: Equatable {
  /// `asOf`: the last sign that the app was running.
  case content(Content, asOf: Date)
  /// There is none: nobody signed in, or the app was never opened.
  case nothing
  /// Written by an app that is newer than this widget.
  case newer
}

extension Reading {
  init(_ data: Data, written: Date) {
    struct Version: Decodable { let v: Int }
    guard let version = try? JSONDecoder().decode(Version.self, from: data).v else { self = .nothing; return }
    guard version == Content.version else { self = version > Content.version ? .newer : .nothing; return }
    guard let content = try? JSONDecoder().decode(Content.self, from: data) else { self = .nothing; return }
    self = .content(content, asOf: max(content.at, written))
  }
}

// MARK: - Reading it

private struct Key: CodingKey, ExpressibleByStringLiteral {
  let stringValue: String
  var intValue: Int? { nil }
  init(stringLiteral value: String) { stringValue = value }
  init?(stringValue: String) { self.stringValue = stringValue }
  init?(intValue: Int) { nil }
}

/// One entry of a list that cannot be read does not take the others with it.
private struct Loose<Value: Decodable>: Decodable {
  let value: Value?
  init(from decoder: Decoder) throws { value = try? Value(from: decoder) }
}

private extension KeyedDecodingContainer where K == Key {
  func maybe<T: Decodable>(_ key: Key) -> T? { (try? decodeIfPresent(T.self, forKey: key)) ?? nil }
  func text(_ key: Key) -> String { maybe(key) ?? "" }
  func date(_ key: Key) -> Date? { maybe(key).flatMap(Self.date) }
  func list<T: Decodable>(_ key: Key) -> [T] { (maybe(key) ?? [Loose<T>]()).compactMap(\.value) }
  func choice<T: RawRepresentable>(_ key: Key, _ otherwise: T) -> T where T.RawValue == String {
    maybe(key).flatMap(T.init(rawValue:)) ?? otherwise
  }

  /// Seconds are enough, and the system's reader does not take every number of digits below them.
  static func date(_ text: String) -> Date? {
    ISO8601DateFormatter().date(from: text.replacing(/\.\d+/, with: ""))
  }
}

extension Content {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    language = it.maybe("language")
    at = it.date("at") ?? .distantPast
    locked = it.maybe("locked") ?? false
    low = it.maybe("low") ?? low
    accounts = it.list("accounts")
    inUse = it.list("in_use")
    windows = it.list("windows")
    tokens = it.maybe("tokens")
    pools = it.list("pools")
  }
}

extension Content.Account {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    id = try it.decode(String.self, forKey: "id")
    name = it.text("name")
    vendor = it.text("vendor")
    vendorName = it.text("vendor_name")
    color = it.maybe("color") ?? color
    colorDark = it.maybe("color_dark") ?? color
    use = it.maybe("use")
    quotas = it.list("quotas")
    amount = it.maybe("amount")
    usedToday = it.maybe("used_today")
    state = it.choice("state", state)
    backAt = it.date("back_at")
  }
}

extension Content.Quota {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    label = it.text("label")
    title = it.maybe("title") ?? label
    left = min(100, max(0, try it.decode(Double.self, forKey: "left")))
    resetsAt = it.date("resets_at")
  }
}

extension Content.Window {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    id = try it.decode(String.self, forKey: "id")
    name = it.text("name")
    vendor = it.text("vendor")
    account = it.maybe("account")
    state = it.choice("state", state)
  }
}

extension Content.Tokens {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    today = try it.decode(Double.self, forKey: "today")
    minute = it.maybe("minute")
    hours = it.list("hours")
    hour = it.maybe("hour") ?? max(0, hours.count - 1)
  }
}

extension Content.Pool {
  init(from decoder: Decoder) throws {
    let it = try decoder.container(keyedBy: Key.self)
    id = try it.decode(String.self, forKey: "id")
    name = it.text("name")
    left = it.maybe("left")
    next = it.maybe("next")
    backAt = it.date("back_at")
    members = it.list("members")
  }
}
