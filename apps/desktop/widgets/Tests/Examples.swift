import Foundation

/// Files as the app writes them, with invented accounts.
enum Example {
  /// Texts that run by themselves count from the real time.
  static let now = Date(timeIntervalSince1970: Date.now.timeIntervalSince1970.rounded())

  /// The sources of the web app, which the widgets take their logos and their rules from.
  static let web = URL(filePath: #filePath).appending(path: "../../../../web/src").standardized

  /// The names of the logos there.
  static var logos: [String] {
    let icons = web.appending(path: "assets/icons")
    return ["providers", "apps"].flatMap { folder in
      (try? FileManager.default.contentsOfDirectory(atPath: icons.appending(path: folder).path)) ?? []
    }
    .filter { $0.hasSuffix(".svg") }.map { String($0.dropLast(4)) }.sorted()
  }

  static func at(_ minutes: Double) -> String { ISO8601DateFormatter().string(from: now + minutes * 60) }

  static func file(_ language: String, locked: Bool = false, change: (inout [String: Any]) -> Void = { _ in }) -> Data {
    let zh = language.hasPrefix("zh")
    let name = { (chinese: String, english: String) in locked ? "" : zh ? chinese : english }
    let quota = { (hours: Double, back: Double, week: Double, weekBack: Double) -> [[String: Any]] in
      [
        ["label": zh ? "5 小时" : "5 hours", "title": zh ? "5 小时额度" : "5-hour quota", "left": hours, "resets_at": at(back)],
        ["label": zh ? "本周" : "Week", "title": zh ? "本周额度" : "Weekly quota", "left": week, "resets_at": at(weekBack)],
      ]
    }
    var file: [String: Any] = [
      "v": 1, "language": language, "at": at(-2), "low": 20,
      "accounts": [
        ["id": "gs", "name": name("公司", "Work"), "vendor": "openai", "vendor_name": "ChatGPT", "color": "#007AFF", "color_dark": "#0A84FF",
         "use": locked ? NSNull() : zh ? "商城后端" : "Shop API", "quotas": quota(81, 134, 64, 4300), "state": "ok"],
        ["id": "zl", "name": name("主力", "Main"), "vendor": "claude", "vendor_name": "Claude", "color": "#AF52DE", "color_dark": "#BF5AF2",
         "use": locked ? NSNull() : zh ? "手机端" : "Phone app", "quotas": quota(12, 41, 71, 7300), "state": "low"],
        ["id": "gr", "name": name("个人", "Personal"), "vendor": "gemini", "vendor_name": "Gemini", "color": "#34C759", "color_dark": "#30D158",
         "quotas": quota(0, 700, 58, 2900), "state": "out", "back_at": at(700)],
        ["id": "sj", "name": name("设计", "Design"), "vendor": "claude", "vendor_name": "Claude", "color": "#00C7BE", "color_dark": "#63E6E2",
         "quotas": quota(54, 95, 80, 5200), "state": "signin"],
        ["id": "km", "name": name("Kimi 接口", "Kimi API"), "vendor": "kimi", "vendor_name": "Kimi", "color": "#5856D6", "color_dark": "#7D7AFF",
         "amount": "¥67.20", "state": "ok", "proxy": NSNull(), "used_today": NSNull()],
      ],
      "in_use": ["gs", "zl"],
      "windows": [
        ["id": "w1", "name": name("手机端", "Phone app"), "vendor": "claude", "account": "zl", "state": "waiting"],
        ["id": "w2", "name": name("商城后端", "Shop API"), "vendor": "openai", "account": "gs", "state": "busy"],
        ["id": "w3", "name": name("官网改版", "Website"), "vendor": "openai", "account": "gs", "state": "idle"],
      ],
      "tokens": ["today": 18_400_000, "minute": 6100, "hour": 18,
                 "hours": [2, 1, 1, 0, 0, 0, 1, 3, 5, 9, 12, 10, 8, 11, 16, 14, 22, 24, 17, 0, 0, 0, 0, 0]],
      "pools": [["id": "p", "name": name("ChatGPT 池", "ChatGPT pool"), "left": 63.5, "next": locked ? NSNull() : "gs", "back_at": NSNull(),
                 "members": [["id": "gs", "left": 81], ["id": "gr", "left": 0], ["id": "zl", "left": 12]]]],
      "proxies": [], "gateway": NSNull(), "something_new": ["a": 1],
    ]
    if locked { file["locked"] = true }
    change(&file)
    return try! JSONSerialization.data(withJSONObject: file)
  }

  static func reading(_ language: String = "zh-CN", locked: Bool = false, written: Date = now, change: (inout [String: Any]) -> Void = { _ in }) -> Reading {
    Reading(file(language, locked: locked, change: change), written: written)
  }

  static func content(_ language: String = "zh-CN", locked: Bool = false, change: (inout [String: Any]) -> Void = { _ in }) -> Content {
    guard case let .content(content, _) = reading(language, locked: locked, change: change) else { fatalError("not read") }
    return content
  }
}

extension Array where Element == [String: Any] {
  /// Change one entry of a list of the file.
  func with(_ id: String, _ change: [String: Any]) -> Self {
    map { $0["id"] as? String == id ? $0.merging(change) { $1 } : $0 }
  }
}
