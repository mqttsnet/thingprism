import AppIntents
import WidgetKit

/// What a widget shows from `date` on.
struct BoardEntry: TimelineEntry {
  let date: Date
  let reading: Reading
  /// The account or pool somebody chose for it.
  var chosen: String?

  /// So long without a sign of the app, and what the file says may be over. The app gives one every 15 minutes.
  static let old: TimeInterval = 45 * 60
}

extension BoardEntry {
  /// The system comes back about this often, which is what it allows a widget in a day; the app asks for it
  /// earlier when something happened (Reload.swift).
  static let again: TimeInterval = 30 * 60

  /// Now, and every later moment at which it reads differently. The system draws them all at once and shows each
  /// in its time, also when it does not come back in time.
  static func timeline(_ reading: Reading, chosen: String? = nil, now: Date = .now) -> Timeline<BoardEntry> {
    var turns: [Date] = []
    if case let .content(content, asOf) = reading { turns = content.turns + [asOf + old] }
    let later = Set(turns).filter { $0 > now && $0 < now + 86400 }.sorted().prefix(20)
    let entries = ([now] + later).map { BoardEntry(date: $0, reading: reading, chosen: chosen) }
    // A quota that comes back is worth a look: the app has the new figure a moment later.
    let next = later.first.map { min($0 + 60, now + again) } ?? now + again
    return Timeline(entries: entries, policy: .after(max(next, now + 5 * 60)))
  }

  static func sample(now: Date = .now) -> BoardEntry { BoardEntry(date: now, reading: .content(.sample(now: now), asOf: now)) }
}

/// For widgets that ask nothing.
struct Plain: TimelineProvider {
  func placeholder(in context: Context) -> BoardEntry { .sample() }

  func getSnapshot(in context: Context, completion: @escaping (BoardEntry) -> Void) {
    completion(context.isPreview ? .sample() : BoardEntry(date: .now, reading: BoardFile.read()))
  }

  func getTimeline(in context: Context, completion: @escaping (Timeline<BoardEntry>) -> Void) {
    completion(BoardEntry.timeline(BoardFile.read()))
  }
}

/// For widgets that let one choose what they are about.
protocol Choosing: WidgetConfigurationIntent {
  var chosen: String? { get }
}

struct Chosen<Choice: Choosing>: AppIntentTimelineProvider {
  func placeholder(in context: Context) -> BoardEntry { .sample() }

  func snapshot(for choice: Choice, in context: Context) async -> BoardEntry {
    context.isPreview ? .sample() : BoardEntry(date: .now, reading: BoardFile.read(), chosen: choice.chosen)
  }

  func timeline(for choice: Choice, in context: Context) async -> Timeline<BoardEntry> {
    BoardEntry.timeline(BoardFile.read(), chosen: choice.chosen)
  }
}
