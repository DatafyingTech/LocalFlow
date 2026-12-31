import SwiftUI
import WidgetKit

@main
struct LocalFlowWidgets: WidgetBundle {
    var body: some Widget { Placeholder() }
}

struct Placeholder: Widget {
    struct Entry: TimelineEntry { let date: Date }
    struct Provider: TimelineProvider {
        func placeholder(in context: Context) -> Entry { Entry(date: .now) }
        func getSnapshot(in context: Context, completion: @escaping (Entry) -> Void) { completion(Entry(date: .now)) }
        func getTimeline(in context: Context, completion: @escaping (Timeline<Entry>) -> Void) {
            completion(Timeline(entries: [Entry(date: .now)], policy: .never))
        }
    }
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "dot", provider: Provider()) { _ in Text("LocalFlow").containerBackground(.background, for: .widget) }
    }
}
