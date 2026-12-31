import SwiftUI

/// A widget without the system around it: what `Bundle.swift` gives to the system and the tests turn into pictures.
struct Card: View {
  enum Kind: String, CaseIterable { case quota, many, tokens, reset, pool, work }

  let kind: Kind
  let wide: Bool
  let entry: BoardEntry

  var body: some View {
    switch entry.reading {
    case let .content(content, _) where !content.accounts.isEmpty:
      let board = Board(content, asOf: entry.asOf, now: entry.date)
      face(board)
        .environment(\.locale, board.texts.locale)
        .widgetURL(link(content))
    case let .content(content, _): Hint(text: Texts(content.language)("open.signIn"))
    case .nothing: Hint(text: Texts()("open.signIn"))
    case .newer: Hint(text: Texts()("open.newer"))
    }
  }

  @ViewBuilder private func face(_ board: Board) -> some View {
    switch kind {
    case .quota:
      if let account = board.content.account(entry.chosen) { QuotaFace(board: board, account: account, wide: wide) } else { Hint(text: board.texts("open.signIn")) }
    case .many: ManyFace(board: board)
    case .tokens: TokensFace(board: board, wide: wide)
    case .reset: ResetFace(board: board)
    case .pool: PoolFace(board: board, pool: board.content.pool(entry.chosen))
    case .work: WorkFace(board: board, wide: wide)
    }
  }

  private func link(_ content: Content) -> URL {
    switch kind {
    case .quota: Page.accounts.link(account: content.account(entry.chosen)?.id)
    case .reset: Page.accounts.link(account: content.nextReset(after: entry.date)?.account.id)
    case .many: Page.accounts.link()
    case .tokens: Page.usage.link()
    case .pool: Page.pools.link()
    case .work: Page.work.link()
    }
  }
}

/// One line that says what to do, while there is nothing to show.
struct Hint: View {
  let text: String

  var body: some View {
    VStack(alignment: .leading) {
      Image("ThingPrism", bundle: Texts.own).resizable().scaledToFit().frame(width: 30, height: 30).foregroundStyle(.secondary).accessibilityHidden(true)
      Spacer(minLength: 8)
      Text(text).font(.system(size: 13, weight: .medium)).fixedSize(horizontal: false, vertical: true)
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
    .widgetURL(Page.overview.link())
  }
}
