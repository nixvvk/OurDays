import AlbumCore
import SwiftUI

/// What the preview says about photos without names when this computer is connected with a code. Only values, no work.
struct FamilySearch: Equatable {
    enum State: Equatable {
        /// The album does not know anybody of this import yet.
        case learning
        case off
        case looking, waiting, finished
        case tomorrow(Date)
        case broken, silent
    }

    var state = State.off
    var whole = false
    /// Photos without names in the chosen days and in the whole library.
    var inDays = 0, inLibrary = 0
    var progress = FamilyLook.Progress()
    var unsure = [String](), chosen = Set<String>(), open = false

    var isOn: Bool { state != .off && state != .learning }

    static let learningText = previewText("Later the album can look for your family in photos without names. It needs more photos with names first.",
                                          "Згодом альбом зможе шукати вашу родину на фото без імен. Спершу йому потрібно більше фото з іменами.")

    /// How far the search is.
    var status: String {
        let done = progress.done.formatted(), all = progress.all.formatted(), family = progress.family.formatted()
        if state == .finished && progress.notHere == 0 {
            return progress.family == 0
                ? previewText("Looked at all \(all) photos. None shows your family for certain.", "Переглянуто всі фото: \(all). На жодному немає впевнено впізнаної родини.")
                : previewText("Looked at all \(all) photos. \(family) show your family and are sent too.", "Переглянуто всі фото: \(all). Із вашою родиною: \(family), їх також буде надіслано.")
        }
        return state == .looking || state == .waiting
            ? previewText("Looking at \(done) of \(all) photos. \(family) show your family.", "Перегляд фото: \(done) із \(all). Із вашою родиною: \(family).")
            : previewText("Looked at \(done) of \(all) photos. \(family) show your family and are sent too.",
                          "Переглянуто фото: \(done) із \(all). Із вашою родиною: \(family), їх також буде надіслано.")
    }

    /// One quiet line: what the person can do, or when it goes on.
    var next: String? {
        switch state {
        case .learning, .off, .finished: return nil
        case .looking: return previewText("You can start now. The next import looks at the rest.", "Можна починати вже зараз. Решту перегляне наступний імпорт.")
        case .waiting: return previewText("The album is busy with new photos. The search goes on by itself. You can also start now.",
                                          "Альбом обробляє нові фото. Пошук продовжиться сам. Можна також починати вже зараз.")
        case let .tomorrow(date):
            let day = date.formatted(.dateTime.day().month(.wide)), time = date.formatted(date: .omitted, time: .shortened)
            return previewText("That is enough for one day. An import after \(day), \(time) looks at the rest.",
                               "На сьогодні досить. Решту перегляне імпорт після \(day), \(time).")
        case .broken: return previewText("The album cannot look at photos at the moment. The next import tries again. If it happens again, ask an administrator to check face recognition.",
                                         "Альбом зараз не може переглядати фото. Наступний імпорт спробує ще раз. Якщо це повториться, попросіть адміністратора перевірити розпізнавання облич.")
        case .silent: return previewText("The album does not answer. The next import looks at the rest.", "Альбом не відповідає. Решту перегляне наступний імпорт.")
        }
    }

    var cloud: String? {
        guard isOn, progress.notHere > 0 else { return nil }
        return previewText("Only in iCloud and not looked at: \(progress.notHere.formatted()). An import looks at them once Photos has them on this Mac.",
                           "Лише в iCloud, тому не переглянуто: \(progress.notHere.formatted()). Імпорт перегляне їх, коли Фото завантажить їх на цей Mac.")
    }
}

/// The box "Also find my family in photos without names" and everything that belongs to it.
struct FamilySearchNote<Picture: View>: View {
    @Binding var search: FamilySearch
    /// A small picture of a photo on this Mac.
    @ViewBuilder let picture: (String) -> Picture

    private func quiet(_ text: String) -> some View {
        Text(text).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if search.state == .learning {
                quiet(FamilySearch.learningText)
            } else {
                Toggle(previewText("Also find my family in photos without names", "Знаходити мою родину також на фото без імен"),
                       isOn: Binding(get: { search.isOn }, set: { search.state = $0 ? .looking : .off })).font(.headline)
                quiet(previewText("The album looks at small copies and keeps none. Only photos that show your family are sent.",
                                  "Альбом переглядає зменшені копії й не зберігає їх. Надсилаються лише фото, на яких є ваша родина."))
                if search.isOn { found }
            }
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
    }

    @ViewBuilder private var found: some View {
        Picker(previewText("Where to look", "Де шукати"), selection: $search.whole) {
            Text(previewText("In the chosen days: \(search.inDays.formatted())", "За вибрані дні: \(search.inDays.formatted())")).tag(false)
            Text(previewText("In the whole library: \(search.inLibrary.formatted())", "В усій медіатеці: \(search.inLibrary.formatted())")).tag(true)
        }.pickerStyle(.radioGroup).labelsHidden()
        if search.whole { quiet(previewText("This can take several imports.", "Це може тривати кілька імпортів.")) }
        Divider()
        if search.state == .looking || search.state == .waiting {
            ProgressView(value: Double(search.progress.done + search.progress.notHere), total: Double(max(1, search.progress.all)))
                .accessibilityLabel(previewText("Search for your family", "Пошук вашої родини"))
        }
        Text(search.status).fixedSize(horizontal: false, vertical: true)
        if let next = search.next { quiet(next) }
        if let cloud = search.cloud { quiet(cloud) }
        if !search.unsure.isEmpty { perhaps }
    }

    @ViewBuilder private var perhaps: some View {
        Divider()
        HStack {
            Text(previewText("Perhaps your family: \(search.unsure.count.formatted())", "Можливо, ваша родина: \(search.unsure.count.formatted())"))
            if !search.chosen.isEmpty { quiet(previewText("Chosen: \(search.chosen.count.formatted())", "Вибрано: \(search.chosen.count.formatted())")) }
            Spacer()
            if search.open {
                let all = search.chosen.count == search.unsure.count
                Button(all ? previewText("Choose none", "Зняти вибір") : previewText("Choose all", "Вибрати всі")) { search.chosen = all ? [] : Set(search.unsure) }
            }
            Button(search.open ? previewText("Close", "Згорнути") : previewText("Look at them", "Переглянути")) { search.open.toggle() }
        }
        if search.open {
            quiet(previewText("Click the photos that belong in the album. They wait there in Sort imports. All others stay on this Mac.",
                              "Натисніть фото, які мають бути в альбомі. Там вони чекатимуть у розділі сортування. Решта залишиться на цьому Mac."))
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 74), alignment: .leading)], alignment: .leading, spacing: 8) {
                ForEach(search.unsure, id: \.self) { id in choice(id) }
            }
        }
    }

    private func choice(_ id: String) -> some View {
        let chosen = search.chosen.contains(id)
        return Button { if chosen { search.chosen.remove(id) } else { search.chosen.insert(id) } } label: {
            picture(id)
                .overlay { RoundedRectangle(cornerRadius: 8).strokeBorder(wizardAccent, lineWidth: chosen ? 3 : 0) }
                .overlay(alignment: .topTrailing) {
                    if chosen { Image(systemName: "checkmark.circle.fill").symbolRenderingMode(.palette).foregroundStyle(.white, wizardAccent).font(.title3).padding(4) }
                }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(previewText("Photo that perhaps shows your family", "Фото, на якому, можливо, ваша родина"))
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}
