import SwiftUI
import WidgetKit

// The parts the widgets are made of, drawn with what the system has: its materials, colours, fonts and symbols.

/// What every part needs to know: the facts, the words, and from when they are.
struct Board {
  var content: Content
  var texts: Texts
  var now: Date
  /// Set when the app has not given a sign for a while.
  var asOf: Date?

  init(_ content: Content, asOf: Date, now: Date) {
    self.content = content
    self.now = now
    texts = Texts(content.language)
    self.asOf = now.timeIntervalSince(asOf) >= BoardEntry.old ? asOf : nil
  }
}

private struct OneColour: EnvironmentKey { static let defaultValue = false }

extension EnvironmentValues {
  /// The system draws the widget in one colour, or in its own tint: on the desktop behind windows, or because
  /// somebody chose it so. Colours say nothing there.
  var oneColour: Bool {
    get { self[OneColour.self] }
    set { self[OneColour.self] = newValue }
  }
}

extension Color {
  init(hex: String) {
    let value = UInt32(hex.dropFirst(), radix: 16) ?? 0x8E8E93
    self.init(.sRGB, red: Double(value >> 16 & 0xFF) / 255, green: Double(value >> 8 & 0xFF) / 255, blue: Double(value & 0xFF) / 255)
  }
}

/// Colours an account has of its own, unless little is left.
struct Tint: ShapeStyle {
  var light: String
  var dark: String
  var level = Level.plain

  init(_ account: Content.Account?, _ level: Level) {
    (light, dark, self.level) = (account?.color ?? "", account?.colorDark ?? "", level)
  }

  func resolve(in environment: EnvironmentValues) -> AnyShapeStyle {
    if environment.oneColour { return AnyShapeStyle(.primary) }
    switch level {
    case .low: return AnyShapeStyle(.orange)
    case .out: return AnyShapeStyle(.red)
    case .plain: return AnyShapeStyle(Color(hex: environment.colorScheme == .dark ? dark : light))
    }
  }
}

/// Words somebody should read. The system's orange is too light for small letters on white.
struct Pressing: ShapeStyle {
  func resolve(in environment: EnvironmentValues) -> AnyShapeStyle {
    if environment.oneColour { return AnyShapeStyle(.primary) }
    return AnyShapeStyle(Color(hex: environment.colorScheme == .dark ? "#FFB340" : "#A05A00"))
  }
}

/// What is left, as a ring that empties, like the batteries of the system.
struct Ring<Middle: View>: View {
  let left: Double?
  let tint: Tint
  var width: CGFloat = 6
  @ViewBuilder let middle: Middle

  var body: some View {
    ZStack {
      Circle().stroke(.quaternary, lineWidth: width)
      if let left, left > 0 {
        Circle().trim(from: 0, to: left / 100)
          .stroke(tint, style: StrokeStyle(lineWidth: width, lineCap: .round))
          .rotationEffect(.degrees(-90))
          .widgetAccentable()
      }
      middle
    }
    .padding(width / 2)
    .accessibilityHidden(true)
  }
}

/// The same as a bar. The number always stands beside it.
struct Bar: View {
  let left: Double?
  let tint: Tint

  var body: some View {
    GeometryReader { room in
      ZStack(alignment: .leading) {
        Capsule().fill(.quaternary)
        if let left, left > 0 {
          Capsule().fill(tint).frame(width: max(room.size.height, room.size.width * left / 100)).widgetAccentable()
        }
      }
    }
    .frame(height: 5)
    .accessibilityHidden(true)
  }
}

/// The logo of a vendor, from the files of the web app (`scripts/build-widgets.mjs`).
struct Logo: View {
  @Environment(\.oneColour) private var oneColour
  let vendor: String
  let size: CGFloat

  var body: some View {
    Group {
      if Texts.own.image(forResource: vendor) == nil {
        Image(systemName: "key.fill").resizable()
      } else if oneColour {
        Image(vendor, bundle: Texts.own).renderingMode(.template).resizable()
      } else {
        Image(vendor, bundle: Texts.own).resizable()
      }
    }
    .scaledToFit()
    .frame(width: size, height: size)
    .accessibilityHidden(true)
  }
}

/// One number people read from a distance, and its unit.
struct Figure: View {
  let value: String
  var unit = ""
  var size: CGFloat = 32

  var body: some View {
    HStack(alignment: .firstTextBaseline, spacing: size > 24 ? 2 : 1) {
      Text(value).font(.system(size: size, weight: .semibold, design: .rounded)).contentTransition(.numericText())
      if !unit.isEmpty {
        Text(unit).font(.system(size: max(11, size * 0.5), weight: .medium, design: .rounded)).foregroundStyle(.secondary)
      }
    }
    .monospacedDigit()
    .lineLimit(1)
    .minimumScaleFactor(0.6)
  }
}

/// The heading of a card that is about no single account.
struct Heading: View {
  let title: String

  var body: some View {
    Text(title).font(.system(size: 12.5, weight: .medium)).foregroundStyle(.secondary).lineLimit(1)
  }
}

/// A name somebody gave. While the app is locked there is none, and what stands there says so.
struct Name: View {
  let board: Board
  let name: String
  var otherwise = ""

  var body: some View {
    if board.content.locked {
      HStack(spacing: 4) {
        Image(systemName: "lock.fill").imageScale(.small).foregroundStyle(.secondary)
        Text(otherwise)
      }
    } else {
      Text(name.isEmpty ? otherwise : name)
    }
  }
}

/// The line at the foot of a small card.
struct Foot: View {
  let board: Board
  let note: Standing.Note
  var pressing = false

  var body: some View {
    Group {
      if let asOf = board.asOf {
        AsOf(asOf: asOf, board: board).foregroundStyle(.secondary)
      } else {
        switch note {
        case let .text(text): Text(text).foregroundStyle(pressing ? AnyShapeStyle(Pressing()) : AnyShapeStyle(.secondary))
        case let .back(date): board.back(date).foregroundStyle(pressing ? AnyShapeStyle(Pressing()) : AnyShapeStyle(.secondary))
        }
      }
    }
    .font(.system(size: 12))
    .lineLimit(1)
    .minimumScaleFactor(0.8)
  }
}

/// From when the figures are, once that matters.
struct AsOf: View {
  let asOf: Date
  let board: Board

  var body: some View {
    let today = Calendar.current.isDate(asOf, inSameDayAs: board.now)
    board.texts.around("asOf", Text(asOf, format: today ? .dateTime.hour().minute() : .dateTime.month().day().hour().minute()))
  }
}

extension Board {
  /// 「2 小时 14 分后恢复」, and it goes on by itself.
  func back(_ date: Date) -> Text {
    switch Span(from: now, to: date) {
    case .soon: Text(texts("backSoon"))
    case .exact: texts.around("back", running(date))
    case let .hours(count): Text(texts("back", texts("hours", count)))
    case let .days(count): Text(texts("back", texts.count("days", count)))
    }
  }

  /// Hours and minutes until then, counted down by the system. macOS 14 can do that only with the seconds.
  func running(_ date: Date) -> Text {
    if #available(macOS 15, *) {
      return Text(.currentDate, format: .offset(to: date, allowedFields: [.hour, .minute], maxFieldCount: 2, sign: .never))
    }
    return Text(timerInterval: now ... date)
  }

  func tint(_ account: Content.Account?, _ level: Level) -> Tint { Tint(account, level) }
}

extension Content.Account {
  /// The name somebody gave it, and that of its vendor while the app is locked.
  var title: String { name.isEmpty ? vendorName : name }
}
