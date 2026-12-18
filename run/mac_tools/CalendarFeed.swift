// Runs as its own app so permission is scoped to Mac Calendar Feed, not the terminal.
import EventKit
import Foundation

func send(_ status: String, rows: [[String]] = [], total: Int = 0) throws {
    let data = try JSONSerialization.data(withJSONObject: [
        "status": status, "rows": rows, "total": total
    ])
    FileHandle.standardOutput.write(data)
}

@main struct CalendarFeed {
    static func main() async throws {
        guard #available(macOS 14.0, *) else { return try send("unsupported") }
        let permission = EKEventStore.authorizationStatus(for: .event)
        if permission == .notDetermined && !CommandLine.arguments.contains("--authorize") {
            return try send("unconfigured")
        }
        if permission == .notDetermined {
            let store = EKEventStore()
            guard try await store.requestFullAccessToEvents() else { return try send("denied") }
        }
        guard EKEventStore.authorizationStatus(for: .event) == .fullAccess else {
            return try send("denied")
        }
        let store = EKEventStore()
        let now = Date()
        let end = Calendar.current.date(byAdding: .day, value: 7, to: now)!
        let predicate = store.predicateForEvents(withStart: now, end: end, calendars: nil)
        let events = store.events(matching: predicate).filter { event in
            event.status != .canceled && event.endDate > now &&
            !(event.attendees ?? []).contains { $0.isCurrentUser && $0.participantStatus == .declined }
        }.sorted { $0.startDate < $1.startDate }
        let day = DateFormatter()
        day.setLocalizedDateFormatFromTemplate("EEE MMM d")
        let time = DateFormatter()
        time.timeStyle = .short
        let rows = events.prefix(10).map { event -> [String] in
            let date = day.string(from: event.startDate)
            let clock = event.isAllDay ? "All day" : time.string(from: event.startDate)
            let title = (event.title ?? "").components(separatedBy: .controlCharacters)
                .joined(separator: " ").trimmingCharacters(in: .whitespaces)
            return [title.isEmpty ? "Untitled event" : String(title.prefix(150)), "\(date) · \(clock)"]
        }
        try send("ok", rows: rows, total: events.count)
    }
}
