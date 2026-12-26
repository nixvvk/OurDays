import AlbumCore
import SwiftUI

/// What the preview says about photos without names when this computer is connected with a code. Only values, no work.
struct FamilySearch: Equatable {
    enum State: Equatable {
        /// The album is asked whether it knows the family.
        case checking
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
    /// This box has just taken the place of "Also send the photos without a name".
    var replaces = false
    var progress = FamilyLook.Progress()
    var unsure = [String](), chosen = Set<String>(), open = false

    var isOn: Bool { ![.checking, .off, .learning].contains(state) }
    var isRunning: Bool { state == .looking || state == .waiting }

    /// How many photos the button sends besides those with names.
    var sends: Int { isOn ? progress.family + chosen.count : 0 }

    static let learningText = previewText("Later the album can look for your family in photos without names. It needs more photos with names first.",
                                          "Згодом альбом зможе шукати вашу родину на фото без імен. Спершу йому потрібно більше фото з іменами.")

    static let replacesText = previewText("The album now knows your family. It looks at small copies, keeps none, and gets only the photos that show them.",
                                          "Альбом уже знає вашу родину. Він переглядає зменшені копії, не зберігає їх і отримує лише фото, на яких вона є.")

    /// How far the search is.
    var status: String {
        let done = progress.done.formatted(), all = progress.all.formatted(), count = progress.family, family = count.formatted()
        let photos = progress.all == 1 ? "photo" : "photos", show = count == 1 ? "shows" : "show"
        if isRunning {
            return previewText("Looking at \(done) of \(all) \(photos). \(family) \(show) your family.", "Перегляд фото: \(done) із \(all). Із вашою родиною: \(family).")
        }
        let sent = previewText("\(family) \(show) your family and will be sent too.", "Із вашою родиною: \(family), \(count == 1 ? "його" : "їх") також буде надіслано.")
        guard state == .finished && progress.done == progress.all else {
            return previewText("Looked at \(done) of \(all) \(photos). ", "Переглянуто фото: \(done) із \(all). ") + sent
        }
        if progress.all == 1 {
            return count == 1 ? previewText("Looked at 1 photo. It shows your family and will be sent too.", "Переглянуто 1 фото. На ньому ваша родина, його також буде надіслано.")
                : previewText("Looked at 1 photo. It does not show your family for certain.", "Переглянуто 1 фото. Вашу родину на ньому впевнено не впізнано.")
        }
        return previewText("Looked at all \(all) photos. ", "Переглянуто всі фото: \(all). ")
            + (count > 0 ? sent : previewText("None shows your family for certain.", "Вашу родину впевнено не впізнано на жодному."))
    }

    /// One quiet line: what the person can do, or when it goes on.
    var next: String? {
        switch state {
        case .checking, .learning, .off, .finished: return nil
        case .looking: return previewText("You can send now. The next import looks at the rest.", "Можна надсилати вже зараз. Решту перегляне наступний імпорт.")
        case .waiting: return previewText("The album is busy with new photos. The search goes on by itself. You can also send now.",
                                          "Альбом обробляє нові фото. Пошук продовжиться сам. Можна також надсилати вже зараз.")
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
        let one = progress.notHere == 1
        return previewText("Only in iCloud and not looked at: \(progress.notHere.formatted()). An import looks at \(one ? "it" : "them") once Photos has \(one ? "it" : "them") on this Mac.",
                           "Лише в iCloud, тому не переглянуто: \(progress.notHere.formatted()). Імпорт перегляне \(one ? "це фото" : "їх"), коли програма «Фотографії» завантажить \(one ? "його" : "їх") на цей Mac.")
    }
}

/// The box "Also find my family in photos without names" and everything that belongs to it.
struct FamilySearchNote<Picture: View>: View {
    @Binding var search: FamilySearch
    let turn: (Bool) -> Void, look: (_ inWholeLibrary: Bool) -> Void
    /// A small picture of a photo on this Mac.
    @ViewBuilder let picture: (String) -> Picture

    private func quiet(_ text: String) -> some View {
        Text(text).foregroundStyle(wizardMuted).fixedSize(horizontal: false, vertical: true)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if search.state == .learning {
                quiet(FamilySearch.learningText)
            } else {
                Toggle(previewText("Also find my family in photos without names", "Знаходити мою родину також на фото без імен"),
                       isOn: Binding(get: { search.isOn }, set: { turn($0) })).font(.headline)
                quiet(search.replaces ? FamilySearch.replacesText : previewText("The album looks at small copies and keeps none. Only photos that show your family are sent.",
                                  "Альбом переглядає зменшені копії й не зберігає їх. Надсилаються лише фото, на яких є ваша родина."))
                if search.isOn { found }
            }
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
    }

    @ViewBuilder private var found: some View {
        Picker(previewText("Where to look", "Де шукати"), selection: Binding(get: { search.whole }, set: { look($0) })) {
            Text(previewText("In the chosen days: \(search.inDays.formatted())", "За вибрані дні: \(search.inDays.formatted())")).tag(false)
            Text(previewText("In the whole library: \(search.inLibrary.formatted())", "В усій медіатеці: \(search.inLibrary.formatted())")).tag(true)
        }.pickerStyle(.radioGroup).labelsHidden()
        if search.whole { quiet(previewText("This can take several imports.", "Це може тривати кілька імпортів.")) }
        Divider()
        if search.isRunning {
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
                              "Натисніть фото, які мають бути в альбомі. Там вони чекатимуть у розділі «Розібрати імпорт». Решта залишиться на цьому Mac."))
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

struct FamilySearchBox: View {
    @ObservedObject var model: Wizard

    var body: some View {
        if model.search?.state == .checking {
            ProgressView(previewText("Asking the album about photos without names…", "Запитуємо альбом про фото без імен…")).controlSize(.small)
        } else if model.search != nil { note }
        else if model.searchUnanswered {
            reason(previewText("The album did not say whether it can look for your family in photos without names. You can send the other photos now.",
                               "Альбом не відповів, чи може він шукати вашу родину на фото без імен. Інші фото можна надіслати вже зараз."),
                   previewText("Try again", "Спробувати ще раз")) { model.prepareSearch() }
        } else if model.searchNeedsCode {
            reason(previewText("The album can also look for your family in photos without names. This Mac needs a code from the album for that.",
                               "Альбом може шукати вашу родину також на фото без імен. Для цього цьому Mac потрібен код від альбому."),
                   previewText("I have a code from the album", "Я маю код від альбому")) { model.enterCode() }
        }
    }

    /// Why there is no search, and the one thing that helps.
    private func reason(_ text: String, _ button: String, _ action: @escaping () -> Void) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(text).fixedSize(horizontal: false, vertical: true)
            QuietLink(button, action: action).disabled(model.scanningPets || model.comparing || model.exporting)
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
    }

    private var note: some View {
        FamilySearchNote(search: Binding(get: { model.search ?? FamilySearch() }, set: { if model.search != nil { model.search = $0 } }),
                         turn: model.searchFamily, look: model.searchWhole) { id in
            LocalThumbnail(id: id, since: nil, takeout: model.source?.takeout, includingArchived: model.policy.includesArchived)
        }
    }
}
