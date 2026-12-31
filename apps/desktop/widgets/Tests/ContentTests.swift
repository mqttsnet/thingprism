import XCTest

final class ContentTests: XCTestCase {
  func testReadsWhatTheAppWrites() throws {
    let content = Example.content()
    XCTAssertEqual(content.accounts.map(\.id), ["gs", "zl", "gr", "sj", "km"])
    XCTAssertEqual(content.inUse, ["gs", "zl"])
    let first = try XCTUnwrap(content.accounts.first)
    XCTAssertEqual(first.vendorName, "ChatGPT")
    XCTAssertEqual(first.quotas.map(\.left), [81, 64])
    XCTAssertEqual(first.quotas.first?.resetsAt, Example.now + 134 * 60)
    XCTAssertEqual(content.accounts.last?.amount, "¥67.20")
    XCTAssertEqual(content.windows.map(\.state), [.waiting, .busy, .idle])
    XCTAssertEqual(content.tokens?.hours.count, 24)
    XCTAssertEqual(content.pools.first?.members.count, 3)
  }

  func testWhatIsMissingOrNewDoesNoHarm() throws {
    let bare = #"{"v":1,"at":"2027-01-01T02:03:04.123456+00:00","accounts":[{"id":"a"},{"name":"no id"},"nonsense",{"id":"b","state":"a new one","quotas":[{"left":140},{"label":"x"}]}]}"#
    guard case let .content(content, asOf) = Reading(Data(bare.utf8), written: .distantPast) else { return XCTFail("not read") }
    XCTAssertEqual(asOf, ISO8601DateFormatter().date(from: "2027-01-01T02:03:04Z"))
    XCTAssertEqual(content.accounts.map(\.id), ["a", "b"])
    XCTAssertEqual(content.accounts[1].state, .ok)
    XCTAssertEqual(content.accounts[1].quotas.map(\.left), [100], "one that cannot be read does not take the others along")
    XCTAssertEqual(content.low, 20)
    XCTAssertNil(content.tokens)
  }

  func testAnotherVersionIsNotGuessedAt() {
    XCTAssertEqual(Example.reading { $0["v"] = 2 }, .newer)
    XCTAssertEqual(Reading(Data(#"{"v":2}"#.utf8), written: .now), .newer)
    for nonsense in ["", "{", "[]", #"{"v":0}"#, #"{"accounts":[]}"#] {
      XCTAssertEqual(Reading(Data(nonsense.utf8), written: .now), .nothing, nonsense)
    }
  }

  /// The app gives a sign by writing the file, also when nothing changed in it.
  func testTheLaterSignCounts() {
    guard case let .content(_, asOf) = Example.reading(written: Example.now - 3600) else { return XCTFail() }
    XCTAssertEqual(asOf, Example.now - 120)
    guard case let .content(_, later) = Example.reading(written: Example.now) else { return XCTFail() }
    XCTAssertEqual(later, Example.now)
  }

  func testLockedNamesNobody() {
    let locked = Example.content(locked: true)
    XCTAssertTrue(locked.locked)
    XCTAssertEqual(locked.accounts.first?.title, "ChatGPT")
    XCTAssertEqual(AccountChoices.all(in: .content(locked, asOf: Example.now)).map(\.name).dropFirst().first, "ChatGPT")
  }

  // MARK: - What can be chosen

  func testAChoiceStaysWhileNobodyIsSignedIn() {
    XCTAssertEqual(AccountChoices.all(in: .nothing).map(\.id), ["auto"])
    XCTAssertEqual(AccountChoices.named(["gs"], in: .nothing).map(\.id), ["gs"])
    XCTAssertEqual(AccountChoices.named(["zl", "auto"], in: Example.reading()).map(\.name), ["主力", AccountChoice.automatic.name])
    XCTAssertEqual(PoolChoices.all(in: Example.reading()).map(\.id), ["auto", "p"])
  }

  // MARK: - Words

  func testBothLanguagesSayEverything() throws {
    let words = try ["en", "zh-Hans"].map { language -> [String: String] in
      let file = try XCTUnwrap(Texts.own.path(forResource: "Localizable", ofType: "strings", inDirectory: nil, forLocalization: language))
      return try XCTUnwrap(NSDictionary(contentsOfFile: file) as? [String: String])
    }
    XCTAssertEqual(Set(words[0].keys), Set(words[1].keys))
    for (key, text) in words[0] {
      XCTAssertEqual(text.components(separatedBy: "%").count, words[1][key]?.components(separatedBy: "%").count, key)
    }

    // Every key that stands in the code is there. A word with a dot in it, or alone in a call of `texts`.
    let folder = URL(filePath: #filePath).appending(path: "../../Widgets").standardized
    let files = try XCTUnwrap(FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil)).compactMap { $0 as? URL }
    var used = Set(Card.Kind.allCases.flatMap { ["\($0.rawValue).name", "\($0.rawValue).about"] })
    for file in files where file.pathExtension == "swift" {
      let code = try String(contentsOf: file, encoding: .utf8)
      for found in code.matches(of: /(?:[tT]exts(?:\.count|\.around)?\(|Texts\([^)]*\)\(|localized: |title: LocalizedStringResource = |title: |isplayRepresentation = |DisplayName\(|description\()"([a-zA-Z.]+)"/) {
        used.insert(String(found.1))
      }
    }
    XCTAssertGreaterThan(used.count, 40)
    XCTAssertEqual(used.subtracting(words[0].keys), [])
  }

  func testTheLanguageOfTheAppCounts() {
    XCTAssertEqual(Texts("en")("balance"), "Balance")
    XCTAssertEqual(Texts("zh-CN")("balance"), "余额")
    XCTAssertEqual(Texts("en").count("days", 1), "1 day")
    XCTAssertEqual(Texts("en").count("days", 3), "3 days")
    XCTAssertEqual(Texts("en").locale.language.languageCode, .english)
    XCTAssertEqual(Texts("zh-CN").locale.language.languageCode, .chinese)
  }
}
