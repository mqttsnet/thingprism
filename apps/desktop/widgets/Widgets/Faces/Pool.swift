import SwiftUI

/// What a pool has left, member by member, and who is next.
struct PoolFace: View {
  let board: Board
  let pool: Content.Pool?

  var body: some View {
    VStack(alignment: .leading, spacing: 4) {
      Name(board: board, name: pool?.name ?? "", otherwise: board.texts("pool")).font(.system(size: 12.5, weight: .medium)).foregroundStyle(.secondary).lineLimit(1)
      if let pool {
        Figure(value: pool.left.map(percent) ?? "—", unit: pool.left == nil ? "" : "%", size: 34)
        HStack(spacing: 3) {
          ForEach(pool.members.prefix(6), id: \.id) { member in
            Bar(left: member.left, tint: board.tint(account(member.id), board.content.level(member.left)))
          }
        }
        .padding(.top, 6)
      }
      Spacer(minLength: 0)
      Foot(board: board, note: note, pressing: pool != nil && pool?.next == nil && !board.content.locked)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .accessibilityElement(children: .combine)
  }

  private func account(_ id: String?) -> Content.Account? { board.content.accounts.first { $0.id == id } }

  private var note: Standing.Note {
    guard let pool else { return .text(board.texts("pool.none")) }
    // While the app is locked, the file does not say who is next.
    if board.content.locked { return .text("") }
    if let next = pool.next { return .text(account(next).map { board.texts("pool.next", $0.title) } ?? "") }
    return pool.backAt.map(Standing.Note.back) ?? .text(board.texts("pool.empty"))
  }
}
