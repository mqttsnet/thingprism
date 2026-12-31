import SwiftUI

/// The windows somebody has open, and whether one waits for them.
struct WorkFace: View {
  let board: Board
  let wide: Bool

  private var windows: [Content.Window] { board.content.windows }
  private func count(_ state: Content.Window.State) -> Int { windows.filter { $0.state == state }.count }

  var body: some View {
    if wide, !windows.isEmpty { list } else { small }
  }

  private var small: some View {
    VStack(alignment: .leading, spacing: 4) {
      Heading(title: board.texts("work.name"))
      Figure(value: String(count(.busy) + count(.waiting)), unit: board.texts("windows.inUse"), size: 34)
      Spacer(minLength: 0)
      Foot(board: board, note: .text(note), pressing: count(.waiting) > 0)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .accessibilityElement(children: .combine)
  }

  private var note: String {
    if windows.isEmpty { return board.texts("windows.none") }
    let waiting = count(.waiting)
    if waiting > 0 { return board.texts.count("windows.waiting", waiting) }
    return board.texts(count(.busy) > 0 ? "windows.fine" : "windows.idle")
  }

  private var list: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack {
        Heading(title: board.texts("work.name"))
        Spacer(minLength: 4)
        if let asOf = board.asOf { AsOf(asOf: asOf, board: board).font(.system(size: 11)).foregroundStyle(.secondary) }
      }
      Spacer(minLength: 4)
      VStack(spacing: 13) {
        ForEach(windows.prefix(3)) { window in row(window) }
      }
      Spacer(minLength: 0)
    }
  }

  private func row(_ window: Content.Window) -> some View {
    let account = board.content.accounts.first { $0.id == window.account }
    return HStack(spacing: 9) {
      Logo(vendor: window.vendor, size: 18)
      Name(board: board, name: window.name, otherwise: account?.vendorName ?? "").font(.system(size: 13.5, weight: .semibold)).layoutPriority(1)
      Text(account?.name ?? "").font(.system(size: 12)).foregroundStyle(.secondary)
      Spacer(minLength: 4)
      Text(board.texts("state.\(window.state.rawValue)"))
        .font(.system(size: 12, weight: window.state == .waiting ? .semibold : .regular))
        .foregroundStyle(window.state == .waiting ? AnyShapeStyle(Pressing()) : window.state == .busy ? AnyShapeStyle(.primary) : AnyShapeStyle(.secondary))
    }
    .lineLimit(1)
    .accessibilityElement(children: .combine)
  }
}
