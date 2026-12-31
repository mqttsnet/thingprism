import SwiftUI
import WidgetKit

/// What was used today, and when.
struct TokensFace: View {
  @Environment(\.oneColour) private var oneColour
  let board: Board
  let wide: Bool

  private var tokens: Content.Tokens? { board.content.tokens }
  private var today: (value: String, unit: String) { tokens.map { tokenParts($0.today) } ?? ("—", "") }

  var body: some View {
    VStack(alignment: .leading, spacing: 4) {
      HStack {
        Heading(title: board.texts("tokens.name"))
        Spacer(minLength: 4)
        if wide { rate.font(.system(size: 12, weight: .medium)).foregroundStyle(.secondary).monospacedDigit() }
      }
      Figure(value: today.value, unit: today.unit, size: 34)
      if !wide, let asOf = board.asOf { AsOf(asOf: asOf, board: board).font(.system(size: 11)).foregroundStyle(.secondary) }
      Spacer(minLength: 4)
      if wide { bars } else { Curve(values: soFar).frame(height: 44).padding(EdgeInsets(top: 0, leading: -16, bottom: -16, trailing: -16)) }
    }
    .accessibilityElement(children: .combine)
  }

  @ViewBuilder private var rate: some View {
    if let asOf = board.asOf {
      AsOf(asOf: asOf, board: board)
    } else if let minute = tokens?.minute {
      let (value, unit) = tokenParts(minute)
      Text(board.texts("perMinute", value + unit))
    }
  }

  private var soFar: [Double] { tokens.map { Array($0.hours.prefix($0.hour + 1)) } ?? [] }

  private var bars: some View {
    let hours = tokens?.hours ?? []
    let most = max(hours.max() ?? 0, 1)
    return HStack(alignment: .bottom, spacing: 3) {
      ForEach(0 ..< 24, id: \.self) { hour in
        // A little for every hour, so that the day can be read off them.
        let share = max(0.05, (hour < hours.count ? hours[hour] : 0) / most)
        let runs = hour == tokens?.hour
        GeometryReader { room in
          RoundedRectangle(cornerRadius: 2, style: .continuous)
            .fill(runs ? AnyShapeStyle(oneColour ? AnyShapeStyle(.primary) : AnyShapeStyle(.blue)) : AnyShapeStyle(.tertiary))
            .frame(height: room.size.height * share)
            .frame(maxHeight: .infinity, alignment: .bottom)
        }
        .widgetAccentable(runs)
      }
    }
    .frame(height: 56)
    .accessibilityHidden(true)
  }
}

/// The hours of a day as a curve along the foot of a card, from edge to edge.
struct Curve: View {
  @Environment(\.oneColour) private var oneColour
  let values: [Double]

  var body: some View {
    let tint = oneColour ? AnyShapeStyle(.primary) : AnyShapeStyle(.teal)
    ZStack {
      Line(values: values, closed: true).fill(tint).opacity(0.18)
      Line(values: values, closed: false).stroke(tint, style: StrokeStyle(lineWidth: 2, lineJoin: .round))
    }
    .widgetAccentable()
    .accessibilityHidden(true)
  }

  private struct Line: Shape {
    let values: [Double]
    let closed: Bool

    func path(in room: CGRect) -> Path {
      // A day that has just begun has one point, and a curve needs two.
      let values = values.count > 1 ? values : [0] + (values.isEmpty ? [0] : values)
      let most = max(values.max() ?? 0, 1)
      let points = values.enumerated().map { index, value in
        CGPoint(x: room.width * Double(index) / Double(values.count - 1), y: room.height - 3 - (room.height - 6) * value / most)
      }
      return Path { path in
        path.addLines(points)
        guard closed else { return }
        path.addLine(to: CGPoint(x: room.width, y: room.height))
        path.addLine(to: CGPoint(x: 0, y: room.height))
        path.closeSubpath()
      }
    }
  }
}
