import SwiftUI

/// How long until the next quota comes back.
struct ResetFace: View {
  let board: Board

  var body: some View {
    let next = board.content.nextReset(after: board.now)
    VStack(alignment: .leading, spacing: 8) {
      if let next {
        HStack(spacing: 6) {
          Logo(vendor: next.account.vendor, size: 18)
          Name(board: board, name: next.account.name, otherwise: next.account.vendorName).font(.system(size: 14, weight: .semibold)).lineLimit(1)
        }
        left(next.at)
          .font(.system(size: 30, weight: .semibold, design: .rounded)).monospacedDigit()
          .lineLimit(2).minimumScaleFactor(0.6)
        Spacer(minLength: 0)
        Foot(board: board, note: .text(board.texts("reset.until")))
      } else {
        Heading(title: board.texts("reset.name"))
        Spacer(minLength: 0)
        Foot(board: board, note: .text(board.texts("reset.none")))
      }
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .accessibilityElement(children: .combine)
  }

  private func left(_ date: Date) -> Text {
    switch Span(from: board.now, to: date) {
    case .soon, .exact: board.running(date)
    case let .hours(count): Text(board.texts("hours", count))
    case let .days(count): Text(board.texts.count("days", count))
    }
  }
}
