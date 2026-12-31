import SwiftUI
import WidgetKit

@main
struct ThingPrismWidgets: WidgetBundle {
  var body: some Widget {
    QuotaWidget()
    ManyWidget()
    TokensWidget()
    ResetWidget()
    PoolWidget()
    WorkWidget()
  }
}

/// A card as the system shows it: on its ground, in the size and in the colours it asks for.
private struct Placed: View {
  @Environment(\.widgetFamily) private var family
  @Environment(\.widgetRenderingMode) private var mode
  let kind: Card.Kind
  let entry: BoardEntry

  var body: some View {
    Card(kind: kind, wide: family == .systemMedium, entry: entry)
      .environment(\.oneColour, mode != .fullColor)
      .containerBackground(.background, for: .widget)
  }
}

struct QuotaWidget: Widget {
  var body: some WidgetConfiguration {
    AppIntentConfiguration(kind: "quota", intent: ChooseAccount.self, provider: Chosen<ChooseAccount>()) { Placed(kind: .quota, entry: $0) }
      .configurationDisplayName("quota.name").description("quota.about").supportedFamilies([.systemSmall, .systemMedium])
  }
}

struct ManyWidget: Widget {
  var body: some WidgetConfiguration {
    StaticConfiguration(kind: "many", provider: Plain()) { Placed(kind: .many, entry: $0) }
      .configurationDisplayName("many.name").description("many.about").supportedFamilies([.systemMedium])
  }
}

struct TokensWidget: Widget {
  var body: some WidgetConfiguration {
    StaticConfiguration(kind: "tokens", provider: Plain()) { Placed(kind: .tokens, entry: $0) }
      .configurationDisplayName("tokens.name").description("tokens.about").supportedFamilies([.systemSmall, .systemMedium])
  }
}

struct ResetWidget: Widget {
  var body: some WidgetConfiguration {
    StaticConfiguration(kind: "reset", provider: Plain()) { Placed(kind: .reset, entry: $0) }
      .configurationDisplayName("reset.name").description("reset.about").supportedFamilies([.systemSmall])
  }
}

struct PoolWidget: Widget {
  var body: some WidgetConfiguration {
    AppIntentConfiguration(kind: "pool", intent: ChoosePool.self, provider: Chosen<ChoosePool>()) { Placed(kind: .pool, entry: $0) }
      .configurationDisplayName("pool.name").description("pool.about").supportedFamilies([.systemSmall])
  }
}

struct WorkWidget: Widget {
  var body: some WidgetConfiguration {
    StaticConfiguration(kind: "work", provider: Plain()) { Placed(kind: .work, entry: $0) }
      .configurationDisplayName("work.name").description("work.about").supportedFamilies([.systemSmall, .systemMedium])
  }
}
