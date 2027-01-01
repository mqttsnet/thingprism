import XCTest

/// What the page of the board is tested against as well (`apps/web/src/features/board/cases.json`): the two never
/// show different numbers.
final class CasesTests: XCTestCase {
  func testTheSameAsTheBoard() throws {
    let file = Example.web.appending(path: "features/board/cases.json")
    let all = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
    let date = { (text: Any?) in (text as? String).flatMap { ISO8601DateFormatter().date(from: $0.replacing(".000Z", with: "Z")) } }
    let now = try XCTUnwrap(date(all["now"]))
    let cases = try XCTUnwrap(all["cases"] as? [[String: Any]])
    XCTAssertGreaterThan(cases.count, 10)

    for one in cases {
      let name = try XCTUnwrap(one["name"] as? String)
      let says = try XCTUnwrap(one["says"] as? [String: Any], name)
      let reading = try Reading(JSONSerialization.data(withJSONObject: XCTUnwrap(one["content"])), written: now)
      guard case let .content(content, _) = reading else { XCTFail("\(name) was not read"); continue }

      XCTAssertEqual(content.account(nil)?.id, says["account"] as? String, name)
      XCTAssertEqual(content.nextReset(after: now)?.account.id, says["next_reset"] as? String, name)
      let standings = try XCTUnwrap(says["standings"] as? [String: [String: Any]], name)
      XCTAssertEqual(Set(content.accounts.map(\.id)), Set(standings.keys), name)
      for account in content.accounts {
        let expected = try XCTUnwrap(standings[account.id])
        let level: Level = ["low": .low, "out": .out][expected["level"] as? String] ?? .plain
        XCTAssertEqual(
          content.standing(account, Texts(content.language)),
          Standing(
            left: expected["left"] as? Double, value: expected["value"] as! String, unit: expected["unit"] as! String, level: level,
            note: date(expected["back"]).map(Standing.Note.back) ?? .text(expected["note"] as! String), pressing: expected["pressing"] as! Bool),
          "\(name): \(account.id)")
      }
      if let tokens = says["tokens"] as? String {
        let (value, unit) = tokenParts(try XCTUnwrap(content.tokens).today)
        XCTAssertEqual(value + unit, tokens, name)
      }
      for (state, count) in says["windows"] as? [String: Int] ?? [:] {
        XCTAssertEqual(content.windows.filter { $0.state.rawValue == state }.count, count, "\(name): \(state)")
      }
    }
  }
}
