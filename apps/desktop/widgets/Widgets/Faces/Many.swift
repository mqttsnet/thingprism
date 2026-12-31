import SwiftUI

/// Up to four accounts side by side, like the batteries of the system.
struct ManyFace: View {
  let board: Board

  var body: some View {
    VStack(spacing: 6) {
      HStack(alignment: .top, spacing: 10) {
        ForEach(board.content.comparable.prefix(4)) { account in
          // A link gives its words the colour of links otherwise.
          Link(destination: Page.accounts.link(account: account.id)) { one(account).foregroundStyle(Color.primary) }
        }
      }
      if let asOf = board.asOf { AsOf(asOf: asOf, board: board).font(.system(size: 11)).foregroundStyle(.secondary) }
    }
  }

  private func one(_ account: Content.Account) -> some View {
    let standing = board.content.standing(account, board.texts)
    return VStack(spacing: 0) {
      Ring(left: standing.left, tint: board.tint(account, standing.level)) { Logo(vendor: account.vendor, size: 20) }
        .frame(width: 58, height: 58)
        .padding(.bottom, 7)
      Figure(value: standing.value, unit: standing.unit, size: 16)
      Text(account.title).font(.system(size: 12))
        .foregroundStyle(standing.pressing ? AnyShapeStyle(Pressing()) : AnyShapeStyle(.secondary)).lineLimit(1)
    }
    .frame(maxWidth: .infinity)
    .accessibilityElement(children: .combine)
  }
}
