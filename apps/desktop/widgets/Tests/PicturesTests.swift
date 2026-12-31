import SwiftUI
import XCTest

/// Draws every widget as the system would, in every size, language and look, and looks whether something came out.
/// With WIDGET_PICTURES=<folder> the pictures stay, one sheet for each language and look.
@MainActor
final class PicturesTests: XCTestCase {
  private struct One {
    let name: String
    let kind: Card.Kind
    var wide = false
    var chosen: String?
    var reading: Reading
  }

  private enum Look: String, CaseIterable { case light, dark, mono }

  private func all(_ language: String) -> [One] {
    let usual = Example.reading(language)
    let old = Example.reading(language, written: Example.now - 3 * 3600) { $0["at"] = Example.at(-180) }
    let locked = Example.reading(language, locked: true)
    return [
      One(name: "quota-s", kind: .quota, reading: usual),
      One(name: "quota-m", kind: .quota, wide: true, reading: usual),
      One(name: "many-m", kind: .many, wide: true, reading: usual),
      One(name: "tokens-s", kind: .tokens, reading: usual),
      One(name: "tokens-m", kind: .tokens, wide: true, reading: usual),
      One(name: "reset-s", kind: .reset, reading: usual),
      One(name: "pool-s", kind: .pool, reading: usual),
      One(name: "work-s", kind: .work, reading: usual),
      One(name: "work-m", kind: .work, wide: true, reading: usual),
      One(name: "quota-s-low", kind: .quota, chosen: "zl", reading: usual),
      One(name: "quota-m-low", kind: .quota, wide: true, chosen: "zl", reading: usual),
      One(name: "quota-s-out", kind: .quota, chosen: "gr", reading: usual),
      One(name: "quota-m-signin", kind: .quota, wide: true, chosen: "sj", reading: usual),
      One(name: "quota-s-amount", kind: .quota, chosen: "km", reading: usual),
      One(name: "quota-m-amount", kind: .quota, wide: true, chosen: "km", reading: usual),
      One(name: "quota-s-old", kind: .quota, reading: old),
      One(name: "quota-m-old", kind: .quota, wide: true, reading: old),
      One(name: "many-m-old", kind: .many, wide: true, reading: old),
      One(name: "tokens-s-old", kind: .tokens, reading: old),
      One(name: "work-m-old", kind: .work, wide: true, reading: old),
      One(name: "quota-s-locked", kind: .quota, reading: locked),
      One(name: "quota-m-locked", kind: .quota, wide: true, reading: locked),
      One(name: "many-m-locked", kind: .many, wide: true, reading: locked),
      One(name: "work-m-locked", kind: .work, wide: true, reading: locked),
      One(name: "pool-s-locked", kind: .pool, reading: locked),
      One(name: "no-accounts-s", kind: .quota, reading: Example.reading(language) { $0["accounts"] = [] }),
      One(name: "nothing-m", kind: .many, wide: true, reading: .nothing),
      One(name: "newer-s", kind: .tokens, reading: .newer),
      One(name: "gallery-quota-m", kind: .quota, wide: true, reading: BoardEntry.sample(now: Example.now).reading),
      One(name: "gallery-many-m", kind: .many, wide: true, reading: BoardEntry.sample(now: Example.now).reading),
    ]
  }

  func testEveryWidgetInEveryLook() throws {
    let folder = ProcessInfo.processInfo.environment["WIDGET_PICTURES"].map { URL(filePath: $0) }
    for language in ["zh-CN", "en"] {
      for look in Look.allCases {
        let cards = all(language)
        for card in cards {
          let picture = try XCTUnwrap(draw(placed(card, look), scale: 2), "\(card.name) \(language) \(look)")
          XCTAssertEqual(picture.width, card.wide ? 728 : 340)
          XCTAssertGreaterThan(colours(in: picture), 4, "\(card.name) \(language) \(look) is empty")
          if let folder { try save(picture, folder.appending(path: "\(language)-\(look.rawValue)/\(card.name).png")) }
        }
        if let folder, let sheet = draw(sheet(cards, look), scale: 1.5) { try save(sheet, folder.appending(path: "\(language)-\(look.rawValue).png")) }
      }
    }
  }

  private func placed(_ one: One, _ look: Look) -> some View {
    Card(kind: one.kind, wide: one.wide, entry: BoardEntry(date: Example.now, reading: one.reading, chosen: one.chosen))
      .environment(\.oneColour, look == .mono)
      .padding(16)
      .frame(width: one.wide ? 364 : 170, height: 170)
      .background(look == .mono ? AnyShapeStyle(.white.opacity(0.14)) : AnyShapeStyle(look == .dark ? Color(white: 0.13) : .white))
      .clipShape(RoundedRectangle(cornerRadius: 24, style: .continuous))
      .environment(\.colorScheme, look == .light ? .light : .dark)
  }

  private func sheet(_ cards: [One], _ look: Look) -> some View {
    let rows = Dictionary(grouping: cards.enumerated(), by: { $0.offset / 5 }).sorted { $0.key < $1.key }.map { $0.value.map(\.element) }
    return VStack(alignment: .leading, spacing: 22) {
      ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
        HStack(spacing: 22) {
          ForEach(row, id: \.name) { one in
            VStack(spacing: 6) {
              self.placed(one, look)
              Text(one.name).font(.system(size: 11)).foregroundStyle(look == .light ? .black : .white)
            }
          }
        }
      }
    }
    .padding(26)
    .background(look == .light ? Color(red: 0.72, green: 0.79, blue: 0.88) : Color(red: 0.16, green: 0.2, blue: 0.3))
  }

  private func draw(_ view: some View, scale: CGFloat) -> CGImage? {
    // Hosted, not with ImageRenderer: that one draws no links.
    let host = NSHostingView(rootView: view)
    host.setFrameSize(host.fittingSize)
    host.layoutSubtreeIfNeeded()
    let (width, height) = (Int(host.bounds.width * scale), Int(host.bounds.height * scale))
    guard let bitmap = NSBitmapImageRep(
      bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8, samplesPerPixel: 4,
      hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
    else { return nil }
    bitmap.size = host.bounds.size
    host.cacheDisplay(in: host.bounds, to: bitmap)
    return bitmap.cgImage
  }

  /// Every logo there is, as the system reads it: it does not understand all of SVG.
  func testEveryLogo() throws {
    let names = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "Assets", withExtension: "car")).path
    XCTAssertTrue(FileManager.default.fileExists(atPath: names))
    let logos = Example.logos
    XCTAssertGreaterThan(logos.count, 20)
    for logo in logos {
      let picture = try XCTUnwrap(draw(Logo(vendor: logo, size: 48).padding(4).background(.white), scale: 1), logo)
      XCTAssertGreaterThan(inked(picture), 0.08, "\(logo) is hardly there")
    }
    guard let folder = ProcessInfo.processInfo.environment["WIDGET_PICTURES"].map({ URL(filePath: $0) }) else { return }
    let sheet = LazyVGrid(columns: Array(repeating: GridItem(.fixed(96)), count: 9), spacing: 14) {
      ForEach(logos, id: \.self) { logo in
        VStack {
          Logo(vendor: logo, size: 44)
          Logo(vendor: logo, size: 22).environment(\.oneColour, true)
          Text(logo).font(.system(size: 10))
        }
      }
    }
    .padding(20).frame(width: 980).background(.white).environment(\.colorScheme, .light)
    try save(XCTUnwrap(draw(sheet, scale: 1.5)), folder.appending(path: "logos.png"))
  }

  /// How much of a picture is not white.
  private func inked(_ picture: CGImage) -> Double {
    let bitmap = NSBitmapImageRep(cgImage: picture)
    let all = bitmap.pixelsWide * bitmap.pixelsHigh
    let inked = (0 ..< all).filter { index in
      guard let c = bitmap.colorAt(x: index % bitmap.pixelsWide, y: index / bitmap.pixelsWide) else { return false }
      return min(c.redComponent, c.greenComponent, c.blueComponent) < 0.9
    }
    return Double(inked.count) / Double(all)
  }

  private func colours(in picture: CGImage) -> Int {
    let bitmap = NSBitmapImageRep(cgImage: picture)
    var seen = Set<UInt32>()
    for x in stride(from: 0, to: bitmap.pixelsWide, by: 3) {
      for y in stride(from: 0, to: bitmap.pixelsHigh, by: 3) {
        guard let c = bitmap.colorAt(x: x, y: y) else { continue }
        let parts = [c.redComponent, c.greenComponent, c.blueComponent, c.alphaComponent]
        seen.insert(parts.reduce(0) { $0 << 4 | UInt32($1 * 15) })
      }
    }
    return seen.count
  }

  private func save(_ picture: CGImage, _ url: URL) throws {
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try XCTUnwrap(NSBitmapImageRep(cgImage: picture).representation(using: .png, properties: [:])).write(to: url)
  }
}
