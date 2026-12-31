import AppIntents

// What 编辑小组件 offers. Nothing chosen, or the first line, means: whichever is in use.

struct ChooseAccount: Choosing {
  static let title: LocalizedStringResource = "choose.account.title"

  @Parameter(title: "choose.account")
  var account: AccountChoice?

  var chosen: String? { account?.id }
}

struct AccountChoice: AppEntity {
  static let typeDisplayRepresentation: TypeDisplayRepresentation = "choose.account"
  static let defaultQuery = AccountChoices()

  let id: String
  let name: String
  var vendor = ""

  static let automatic = AccountChoice(id: Content.automatic, name: String(localized: "choose.account.auto", bundle: Texts.own))

  var displayRepresentation: DisplayRepresentation {
    vendor.isEmpty ? DisplayRepresentation(title: "\(name)") : DisplayRepresentation(title: "\(name)", subtitle: "\(vendor)")
  }
}

struct AccountChoices: EntityQuery {
  func entities(for ids: [String]) async throws -> [AccountChoice] { Self.named(ids, in: BoardFile.read()) }
  func suggestedEntities() async throws -> [AccountChoice] { Self.all(in: BoardFile.read()) }
  func defaultResult() async -> AccountChoice? { .automatic }

  static func all(in reading: Reading) -> [AccountChoice] {
    guard case let .content(content, _) = reading else { return [.automatic] }
    return [.automatic] + content.accounts.map { AccountChoice(id: $0.id, name: $0.title, vendor: $0.name.isEmpty ? "" : $0.vendorName) }
  }

  /// One that is not in the file at the moment, because nobody is signed in, stays chosen.
  static func named(_ ids: [String], in reading: Reading) -> [AccountChoice] {
    let known = all(in: reading)
    return ids.map { id in known.first { $0.id == id } ?? AccountChoice(id: id, name: "—") }
  }
}

struct ChoosePool: Choosing {
  static let title: LocalizedStringResource = "choose.pool.title"

  @Parameter(title: "choose.pool")
  var pool: PoolChoice?

  var chosen: String? { pool?.id }
}

struct PoolChoice: AppEntity {
  static let typeDisplayRepresentation: TypeDisplayRepresentation = "choose.pool"
  static let defaultQuery = PoolChoices()

  let id: String
  let name: String

  static let automatic = PoolChoice(id: Content.automatic, name: String(localized: "choose.pool.auto", bundle: Texts.own))

  var displayRepresentation: DisplayRepresentation { DisplayRepresentation(title: "\(name)") }
}

struct PoolChoices: EntityQuery {
  func entities(for ids: [String]) async throws -> [PoolChoice] { Self.named(ids, in: BoardFile.read()) }
  func suggestedEntities() async throws -> [PoolChoice] { Self.all(in: BoardFile.read()) }
  func defaultResult() async -> PoolChoice? { .automatic }

  static func all(in reading: Reading) -> [PoolChoice] {
    guard case let .content(content, _) = reading else { return [.automatic] }
    return [.automatic] + content.pools.map { PoolChoice(id: $0.id, name: $0.name.isEmpty ? String(localized: "pool", bundle: Texts.own) : $0.name) }
  }

  static func named(_ ids: [String], in reading: Reading) -> [PoolChoice] {
    let known = all(in: reading)
    return ids.map { id in known.first { $0.id == id } ?? PoolChoice(id: id, name: "—") }
  }
}
