import Foundation

/// The one file of the app that a widget may read. The app writes it, whole at a time; its folder and everything
/// else in it, the database above all, are closed to the widgets (Entitlements.plist).
enum BoardFile {
  /// `com.mqttsnet.thingprism.widgets` lives in `com.mqttsnet.thingprism`.
  static let app = (Bundle.main.bundleIdentifier ?? "").split(separator: ".").dropLast().joined(separator: ".")

  static var url: URL {
    // The sandbox gives an extension a home of its own. The file lies in the person's.
    let home = getpwuid(getuid()).map { String(cString: $0.pointee.pw_dir) } ?? NSHomeDirectory()
    return URL(filePath: home).appending(path: "Library/Application Support/\(app)/board.json")
  }

  static func read() -> Reading {
    guard let data = try? Data(contentsOf: url) else { return .nothing }
    let written = try? FileManager.default.attributesOfItem(atPath: url.path)[.modificationDate] as? Date
    return Reading(data, written: written ?? .distantPast)
  }
}
