import WidgetKit
import XCTest

/// The rules are those of the board (`surface/figures.ts`): what these say there, they say here.
final class FiguresTests: XCTestCase {
  private let texts = Texts("zh-CN")
  private let now = Example.now

  private func standing(_ change: [String: Any], id: String = "gs") -> Standing {
    let content = Example.content { $0["accounts"] = ($0["accounts"] as! [[String: Any]]).with(id, change) }
    return content.standing(content.accounts.first { $0.id == id }!, texts)
  }

  func testWhichAccount() {
    let content = Example.content()
    XCTAssertEqual(content.account(nil)?.id, "gs", "the one in use")
    XCTAssertEqual(content.account("auto")?.id, "gs")
    XCTAssertEqual(content.account("km")?.id, "km")
    XCTAssertEqual(content.account("gone")?.id, "gs")
    let idle = Example.content {
      $0["in_use"] = [String]()
      $0["accounts"] = ($0["accounts"] as! [[String: Any]]).with("gs", ["state": "off"])
    }
    XCTAssertEqual(idle.account(nil)?.id, "zl", "one that was turned off is not offered")
    XCTAssertEqual(idle.comparable.map(\.id), ["zl", "gr", "sj", "km"])
  }

  func testWhatIsSaidOfAnAccount() {
    XCTAssertEqual(standing([:]), Standing(left: 81, value: "81", unit: "%", note: .text("5 小时额度")))
    let low = standing([:], id: "zl")
    XCTAssertEqual(low.level, .low)
    XCTAssertEqual(low.note, .back(now + 41 * 60))
    XCTAssertTrue(low.pressing)
    let out = standing([:], id: "gr")
    XCTAssertEqual(out.level, .out)
    XCTAssertEqual(out.note, .back(now + 700 * 60))
    XCTAssertEqual(standing([:], id: "sj").note, .text("需要重新登录"))
    XCTAssertEqual(standing(["state": "held"]).note, .text("代理不可用"))
    XCTAssertFalse(standing(["state": "off"]).pressing)
    XCTAssertEqual(standing([:], id: "km"), Standing(left: nil, value: "¥67.20", note: .text("余额")))
    XCTAssertEqual(standing(["amount": NSNull(), "used_today": 812_000], id: "km"), Standing(left: nil, value: "812", unit: "k", note: .text("今天用了")))
    XCTAssertEqual(standing(["amount": NSNull()], id: "km"), Standing(left: nil, value: "—", note: .text("额度未知")), "unknown is not 0")
  }

  func testNextReset() throws {
    XCTAssertEqual(try XCTUnwrap(Example.content().nextReset(after: now)).account.id, "zl")
    // In an hour that one is through, and whoever has to sign in waits for nothing.
    XCTAssertEqual(try XCTUnwrap(Example.content().nextReset(after: now + 3600)).account.id, "gs")
    XCTAssertNil(Example.content { $0["accounts"] = [["id": "a", "quotas": [["left": 100, "resets_at": Example.at(20)]]]] }.nextReset(after: now))
  }

  func testNumbers() {
    for (count, text) in [(812, "812"), (6100, "6.1k"), (18_000, "18k"), (999_400, "999k"), (1_200_000, "1.2M"), (18_400_000, "18.4M"), (120_600_000, "121M")] {
      let (value, unit) = tokenParts(Double(count))
      XCTAssertEqual(value + unit, text)
    }
  }

  func testHowFarAway() {
    let span = { (minutes: Double) in Span(from: self.now, to: self.now + minutes * 60) }
    XCTAssertEqual(span(-5), .soon)
    XCTAssertEqual(span(0.3), .soon)
    XCTAssertEqual(span(134), .exact)
    XCTAssertEqual(span(700), .hours(11), "whole hours that are left")
    XCTAssertEqual(span(1500), .days(1))
    XCTAssertEqual(span(4300), .days(3))
  }

  // MARK: - When it is drawn

  func testDrawnAheadForEveryTurn() {
    let timeline = BoardEntry.timeline(Example.reading(), now: now)
    let dates = timeline.entries.map(\.date)
    XCTAssertEqual(dates.first, now)
    XCTAssertEqual(dates, dates.sorted())
    XCTAssertTrue(dates.contains(now + 41 * 60), "when the first quota comes back")
    XCTAssertTrue(dates.contains(now + 60 * 60), "when the figures count as old, should the system not come back")
    XCTAssertTrue(dates.contains(now + 100 * 60), "from when on the hours to 700 minutes are said exactly")
    XCTAssertLessThanOrEqual(dates.count, 21)
    XCTAssertEqual(timeline.policy, .after(now + 30 * 60))

    let soon = BoardEntry.timeline(Example.reading { $0["accounts"] = ($0["accounts"] as! [[String: Any]]).with("zl", ["quotas": [["left": 3, "resets_at": Example.at(12)]]]) }, now: now)
    XCTAssertEqual(soon.policy, .after(now + 13 * 60), "looks again right after a quota came back")
    XCTAssertEqual(BoardEntry.timeline(.nothing, now: now).policy, .after(now + 30 * 60))
    XCTAssertEqual(BoardEntry.timeline(.nothing, now: now).entries.count, 1)
  }

  func testOldOnlyAfterAWhile() {
    let reading = Example.reading()
    XCTAssertNil(BoardEntry(date: now + 44 * 60, reading: reading).asOf)
    XCTAssertEqual(BoardEntry(date: now + 45 * 60, reading: reading).asOf, now)

    // The app gave its last sign 40 minutes ago. The system comes a little late: nothing is said yet.
    let late = BoardEntry.timeline(reading, now: now + 40 * 60).entries
    XCTAssertEqual(late.map { $0.asOf != nil }, late.map { $0.date >= now + 100 * 60 })
    // It was quit long ago: every one says so.
    XCTAssertTrue(BoardEntry.timeline(reading, now: now + 46 * 60).entries.allSatisfy { $0.asOf == now })
  }

  func testLinks() {
    XCTAssertEqual(Page.usage.link().absoluteString, "thingprism://open?page=usage")
    XCTAssertEqual(Page.accounts.link(account: "0194-ab").absoluteString, "thingprism://open?page=accounts&account=0194-ab")
    XCTAssertEqual(Page.accounts.link(account: "a&page=x").absoluteString, "thingprism://open?page=accounts&account=a%26page%3Dx")
  }

  /// Everybody sees the gallery: nothing in it is anybody's own.
  func testTheGalleryIsMadeUp() {
    guard case let .content(sample, _) = BoardEntry.sample().reading else { return XCTFail() }
    XCTAssertEqual(sample.accounts.count, 4)
    XCTAssertFalse(sample.accounts.contains { $0.name.hasPrefix("sample") })
    XCTAssertNotNil(sample.nextReset(after: .now))
  }
}
