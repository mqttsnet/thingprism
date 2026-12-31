import Foundation

extension Content {
  /// For the gallery: made up, and never anybody's own accounts, which stand on everybody's screen there.
  static func sample(now: Date = .now) -> Content {
    let texts = Texts()
    func account(_ id: String, _ name: String, _ vendor: (String, String), _ colors: (String, String), hours: (Double, Double), week: (Double, Double), use: String? = nil) -> Account {
      Account(
        id: id, name: texts("sample.\(name)"), vendor: vendor.0, vendorName: vendor.1, color: colors.0, colorDark: colors.1, use: use.map { texts("sample.window.\($0)") },
        quotas: [
          Quota(label: texts("sample.fiveHours"), title: texts("sample.fiveHours.title"), left: hours.0, resetsAt: now + hours.1 * 60),
          Quota(label: texts("sample.week"), title: texts("sample.week"), left: week.0, resetsAt: now + week.1 * 60),
        ])
    }
    let (openai, claude) = (("openai", "ChatGPT"), ("claude", "Claude"))
    return Content(
      at: now,
      accounts: [
        account("a", "work", openai, ("#007AFF", "#0A84FF"), hours: (81, 134), week: (64, 4300), use: "shop"),
        account("b", "main", claude, ("#AF52DE", "#BF5AF2"), hours: (93, 201), week: (71, 7300), use: "phone"),
        account("c", "own", openai, ("#34C759", "#30D158"), hours: (46, 41), week: (58, 2900)),
        account("d", "design", claude, ("#00C7BE", "#63E6E2"), hours: (54, 95), week: (80, 5200)),
      ],
      inUse: ["a", "b"],
      windows: [
        Window(id: "a", name: texts("sample.window.shop"), vendor: "openai", account: "a", state: .busy),
        Window(id: "b", name: texts("sample.window.phone"), vendor: "claude", account: "b", state: .waiting),
        Window(id: "c", name: texts("sample.window.site"), vendor: "openai", account: "a", state: .idle),
      ],
      tokens: Tokens(today: 18_400_000, minute: 6100, hours: [2, 1, 1, 0, 0, 0, 1, 3, 5, 9, 12, 10, 8, 11, 16, 14, 22, 24, 17], hour: 18),
      pools: [Pool(id: "a", name: texts("sample.pool"), left: 64, next: "a", members: [.init(id: "a", left: 81), .init(id: "c", left: 46)])]
    )
  }
}
