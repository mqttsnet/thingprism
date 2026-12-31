import Foundation

/// What stands on the widgets, worked out of the facts alone, by the same rules as the board of the app
/// (`apps/web/src/features/board/surface/figures.ts`): two places never say two things.

enum Level { case plain, low, out }

/// What an account has left and what there is to say about it.
struct Standing: Equatable {
  enum Note: Equatable {
    case text(String)
    /// Comes back then.
    case back(Date)
  }

  /// Percent for a ring or a bar; none: nothing to measure.
  var left: Double?
  /// The number people read, and its unit.
  var value: String
  var unit = ""
  var level = Level.plain
  var note: Note
  /// Somebody should look at it.
  var pressing = false
}

extension Content {
  static let automatic = "auto"

  /// The chosen account, else the one in use, else the first.
  func account(_ chosen: String?) -> Account? {
    let byID = { (id: String?) in id.flatMap { id in accounts.first { $0.id == id } } }
    return byID(chosen) ?? byID(inUse.first) ?? accounts.first { $0.state != .off }
  }

  func pool(_ chosen: String?) -> Pool? { pools.first { $0.id == chosen } ?? pools.first }

  /// Whoever turned an account off does not want to see it beside the others.
  var comparable: [Account] { accounts.filter { $0.state != .off } }

  func level(_ left: Double?) -> Level {
    guard let left else { return .plain }
    return left <= 0 ? .out : left < low ? .low : .plain
  }

  /// The quota that decides: the one that runs out first, or a longer one once little is left of that. A full five
  /// hours help nobody whose week is used up.
  func decisive(_ account: Account) -> Quota? {
    let tightest = account.quotas.min { $0.left < $1.left }
    return level(tightest?.left) == .plain ? account.quotas.first : tightest
  }

  /// Unknown stays unknown: it is never 0.
  func standing(_ account: Account, _ texts: Texts) -> Standing {
    let lead = decisive(account)
    var it = Standing(left: lead?.left, value: "—", note: .text(texts("unknown")))
    if let lead {
      (it.value, it.unit) = (percent(lead.left), "%")
    } else if let amount = account.amount {
      it.value = amount
    } else if let used = account.usedToday {
      (it.value, it.unit) = tokenParts(used)
    }
    it.level = account.state == .out ? .out : level(lead?.left)

    switch account.state {
    case .signin: (it.note, it.pressing) = (.text(texts("signin")), true)
    case .held: (it.note, it.pressing) = (.text(texts("held")), true)
    case .off: it.note = .text(texts("off"))
    case .ok, .low, .out:
      // Once little is left, people ask when there will be more.
      let back = account.state == .out ? account.backAt ?? lead?.resetsAt : it.level == .low ? lead?.resetsAt : nil
      if let back {
        (it.note, it.pressing) = (.back(back), true)
      } else if let lead {
        it.note = .text(lead.title)
      } else if account.amount != nil {
        it.note = .text(texts("balance"))
      } else if account.usedToday != nil {
        it.note = .text(texts("usedToday"))
      }
    }
    return it
  }

  /// Whose quota comes back next. A full one has nothing to wait for.
  func nextReset(after now: Date) -> (account: Account, at: Date)? {
    comparable.filter { $0.state != .signin }
      .compactMap { account -> (account: Account, at: Date)? in
        let lead = account.quotas.first
        let at = account.state == .out ? account.backAt ?? lead?.resetsAt : (lead?.left ?? 100) < 100 ? lead?.resetsAt : nil
        return at.flatMap { $0 > now ? (account, $0) : nil }
      }
      .min { $0.at < $1.at }
  }

  /// The moments at which something on a widget reads differently although nobody wrote anything new.
  var turns: [Date] {
    let backs = accounts.flatMap { [$0.backAt] + $0.quotas.map(\.resetsAt) } + pools.map(\.backAt)
    return backs.compactMap(\.self).flatMap { [$0, $0 - Span.hours, $0 - Span.days] }
  }
}

/// How far away something is decides how exactly it is said.
enum Span: Equatable {
  static let hours: TimeInterval = 10 * 3600
  static let days: TimeInterval = 24 * 3600

  case soon, exact, hours(Int), days(Int)

  init(from now: Date, to date: Date) {
    let minutes = Int((date.timeIntervalSince(now) / 60).rounded())
    switch minutes {
    case ..<1: self = .soon
    case ..<(10 * 60): self = .exact
    case ..<(24 * 60): self = .hours(minutes / 60)
    default: self = .days(Int((Double(minutes) / 1440).rounded()))
    }
  }
}

func percent(_ left: Double) -> String { String(Int(left.rounded())) }

/// `12400000` as 12.4 and M, to set the unit smaller.
func tokenParts(_ count: Double) -> (value: String, unit: String) {
  let trim = { (value: Double) in
    guard value < 100 else { return String(Int(value.rounded())) }
    let text = String(format: "%.1f", value)
    return text.hasSuffix(".0") ? String(text.dropLast(2)) : text
  }
  if count < 1000 { return (String(Int(count)), "") }
  return count < 1_000_000 ? (trim(count / 1000), "k") : (trim(count / 1_000_000), "M")
}
