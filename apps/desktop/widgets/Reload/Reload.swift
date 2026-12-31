import WidgetKit

/// Asks the system to look at the widgets again: the app wrote something new into their file. The system decides
/// when, and allows a widget some 40 to 70 looks a day.
///
/// WidgetKit speaks Swift only, and it listens to the app's own program only: from a second one in the same
/// bundle it answers with an error. So the app loads this library and calls it (`thingprism_widgets_reload`).
@_cdecl("thingprism_widgets_reload")
public func reload() {
  WidgetCenter.shared.reloadAllTimelines()
}
