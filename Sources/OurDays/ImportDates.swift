import AlbumCore
import SwiftUI

private func datesText(_ en: String, _ uk: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? uk : en
}

extension Wizard {
    /// Beside a number that counts only these days. Without it a few photos look like a mistake.
    var chosenDays: String {
        func day(_ date: Date) -> String { date.formatted(date: .abbreviated, time: .omitted) }
        switch (policy.startDate, policy.endDate) {
        case let (start?, end?): return datesText(", \(day(start)) – \(day(end))", ", \(day(start)) – \(day(end))")
        case let (start?, nil): return datesText(" since \(day(start))", " від \(day(start))")
        case let (nil, end?): return datesText(" until \(day(end))", " до \(day(end))")
        default: return ""
        }
    }
}

struct ImportDates: View {
    @ObservedObject var model: Wizard

    var body: some View {
        let proposed = model.proposedStart
        let suggestion = proposed == nil ? model.album?.suggestedStart(history: model.history) : nil
        let calendar = Calendar.current
        let date = Binding<Date>(
            get: { model.policy.startDate ?? proposed ?? suggestion ?? calendar.startOfDay(for: Date()) },
            set: { model.chooseDates(start: calendar.startOfDay(for: $0), end: model.policy.endDate) })
        VStack(alignment: .leading, spacing: 8) {
            Picker(datesText("Date range", "Період"), selection: Binding(
                get: { model.policy.startDate != nil },
                set: { model.chooseDates(start: $0 ? date.wrappedValue : nil, end: model.policy.endDate) })) {
                Text(datesText("Everything", "Усі дати")).tag(false)
                Text(datesText("Since a date", "Від дати")).tag(true)
            }.pickerStyle(.segmented).frame(maxWidth: 430)
            if model.policy.startDate != nil {
                DatePicker(datesText("Taken on or after", "Знято починаючи з"),
                           selection: date, displayedComponents: .date).fixedSize()
                Text(model.videoOnly
                     ? datesText("Earlier videos and videos without a capture date stay out.",
                                 "Раніші відео та відео без дати знімання буде пропущено.")
                     : model.wantsVideos
                     ? datesText("Earlier photos and videos stay out, and so do those without a capture date.",
                                 "Раніші фото й відео, а також фото й відео без дати знімання буде пропущено.")
                     : datesText("Earlier photos and photos without a capture date stay out.",
                                 "Раніші фото та фото без дати знімання буде пропущено."))
                    .foregroundStyle(.secondary)
            }
            ForEach(model.dateNotes, id: \.self) { Text($0).fixedSize(horizontal: false, vertical: true) }
            LatePhotosLine(model: model) { model.includeLatePhotos() }
            Toggle(datesText("End on a date", "До дати включно"), isOn: Binding(
                get: { model.policy.endDate != nil },
                set: { model.chooseDates(start: model.policy.startDate, end: $0 ? Date() : nil) }))
            if model.policy.endDate != nil {
                DatePicker(datesText("Taken through", "Знято до включно"), selection: Binding(
                    get: { model.policy.endDate ?? Date() },
                    set: { model.chooseDates(start: model.policy.startDate, end: calendar.startOfDay(for: $0)) }), displayedComponents: .date)
            }
            if let suggestion, model.policy.startDate != suggestion {
                let day = suggestion.formatted(date: .abbreviated, time: .omitted)
                Text(datesText("This Mac has no import history for this album, so starting 30 days before its newest photo gives you some overlap.",
                               "На цьому Mac немає історії імпорту в цей альбом, тому радимо почати за 30 днів до найновішого фото, щоб охопити недавні знімки."))
                Button(datesText("Start on \(day)", "Почати з \(day)")) { date.wrappedValue = suggestion }
            }
        }
        .disabled(model.history.unfinished)
    }
}

struct LatePhotosLine: View {
    @ObservedObject var model: Wizard
    let include: () -> Void

    var body: some View {
        if let late = model.latePhotos {
            HStack {
                Text(late.count == 1
                     ? datesText("1 photo from the 30 days before also matches and was not sent.", "Ще 1 фото за 30 попередніх днів підходить і не було надіслане.")
                     : datesText("\(late.count.formatted()) photos from the 30 days before also match and were not sent.",
                                 "Фото за 30 попередніх днів, які теж підходять і не були надіслані: \(late.count.formatted())."))
                    .fixedSize(horizontal: false, vertical: true)
                Button(late.count == 1 ? datesText("Include it", "Додати його") : datesText("Include them", "Додати їх"), action: include)
            }
        }
    }
}

struct ImportYears: View {
    let plan: Plan

    var body: some View {
        let counts = plan.selectedByYear()
        if !counts.isEmpty {
            DisclosureGroup(datesText("Selected by year", "Вибрано за роками")) {
                ForEach(counts.keys.sorted(by: >), id: \.self) { year in
                    HStack {
                        Text(year == 0 ? datesText("Date unknown", "Дата невідома") : String(year))
                        Spacer()
                        Text((counts[year] ?? 0).formatted()).monospacedDigit()
                    }
                }
            }
        }
    }
}
