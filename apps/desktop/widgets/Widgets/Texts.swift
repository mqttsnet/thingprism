import SwiftUI

/// The words on a widget: in the language of the app's interface, which the file names, and in the system's while
/// there is no file. The gallery and the settings of a widget are the system's and always speak its language.
struct Texts {
  static let own = Bundle(for: Anchor.self)
  private final class Anchor {}

  let language: String
  private let words: Bundle

  init(_ language: String? = nil) {
    let known = language.map { $0.hasPrefix("zh") ? "zh-Hans" : "en" }
    self.language = known ?? Self.own.preferredLocalizations.first ?? "en"
    words = Self.own.path(forResource: self.language, ofType: "lproj").flatMap(Bundle.init(path:)) ?? Self.own
  }

  func callAsFunction(_ key: String, _ values: CVarArg...) -> String {
    String(format: words.localizedString(forKey: key, value: nil, table: nil), arguments: values)
  }

  /// How many: one has a sentence of its own.
  func count(_ key: String, _ count: Int) -> String { count == 1 ? self("\(key).one") : self(key, count) }

  /// A sentence with something in it that changes by itself.
  func around(_ key: String, _ running: Text) -> Text {
    let parts = words.localizedString(forKey: key, value: nil, table: nil).components(separatedBy: "%@")
    return Text("\(parts[0])\(running)\(parts.count > 1 ? parts[1] : "")")
  }

  /// Dates and times in that language, in the way of the region that is set in the system.
  var locale: Locale {
    var parts = Locale.Components(locale: .current)
    parts.languageComponents = Locale.Language.Components(identifier: language)
    return Locale(components: parts)
  }
}
