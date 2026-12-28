import AlbumCore
import Photos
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
    /// Small copies may be loaded from iCloud.
    var fromCloud = false
    /// Photos without names in the chosen days and in the whole library.
    var inDays = 0, inLibrary = 0
    /// This box has just taken the place of "Also send the photos without a name".
    var replaces = false
    var progress = FamilyLook.Progress()
    var sure = Set<String>(), omittedSure = Set<String>()
    var unsure = [String](), chosen = Set<String>(), open = false
    /// The one that is shown large.
    var large: String?

    mutating func choose(_ id: String) { if chosen.remove(id) == nil { chosen.insert(id) } }

    /// The photo before (-1) or after (1) this one. More can arrive while somebody looks.
    func beside(_ id: String, _ step: Int) -> String? {
        guard let at = unsure.firstIndex(of: id), unsure.indices.contains(at + step) else { return nil }
        return unsure[at + step]
    }

    var isOn: Bool { ![.checking, .off, .learning].contains(state) }
    var isRunning: Bool { state == .looking || state == .waiting }

    /// How many photos the button sends besides those with names.
    var sends: Int { isOn ? sure.count - omittedSure.count + chosen.count : 0 }

    static var choiceTitle: String { previewText("Find family in photos without names", "Знайти родину на фото без імен") }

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
        if progress.all == 0 {
            return previewText("No photos without names to check in this range.", "У цьому періоді немає фото без імен для перевірки.")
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
        let count = progress.notHere.formatted()
        return fromCloud
            ? previewText("Could not be loaded from iCloud: \(count). The next import tries again.", "Не вдалося завантажити з iCloud: \(count). Наступний імпорт спробує ще раз.")
            : previewText("Only in iCloud and not looked at: \(count).", "Лише в iCloud, тому не переглянуто: \(count).")
    }
}


/// Search settings and possible family matches in Preview.
struct FamilySearchNote<Picture: View>: View {
    @StateObject private var display = ReviewDisplay()
    var integrated = false
    @Binding var search: FamilySearch
    let turn: (Bool) -> Void, look: (_ inWholeLibrary: Bool) -> Void, load: (_ fromCloud: Bool) -> Void
    /// A picture of a photo on this Mac: a tile, or as large as there is room.
    @ViewBuilder let picture: (_ id: String, _ large: Bool, _ side: CGFloat) -> Picture

    private func quiet(_ text: String) -> some View {
        Text(text).foregroundStyle(wizardMuted).fixedSize(horizontal: false, vertical: true)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if search.state == .learning {
                quiet(FamilySearch.learningText)
            } else {
                Toggle(FamilySearch.choiceTitle,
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
        if integrated && !search.isRunning && (!search.sure.isEmpty || !search.unsure.isEmpty) {
            quiet(previewText("Review the marked photos in the grid above. Only ticked photos will be sent.",
                              "Перегляньте фото з позначками вгорі. Буде надіслано лише вибрані фото."))
        } else {
            Text(search.status).fixedSize(horizontal: false, vertical: true)
        }
        if let next = search.next { quiet(next) }
        if let cloud = search.cloud { quiet(cloud) }
        if search.fromCloud || search.progress.notHere > 0 {
            Toggle(previewText("Also look at photos that are only in iCloud", "Переглядати також фото, які є лише в iCloud"),
                   isOn: Binding(get: { search.fromCloud }, set: { load($0) }))
            quiet(previewText("The app loads small copies. This uses the internet and can take long. Photos that will be sent are loaded in full.",
                              "Програма завантажує зменшені копії. Для цього потрібен інтернет, і це може тривати довго. Фото для надсилання завантажуються повністю."))
        }
        if !integrated && !search.unsure.isEmpty { perhaps }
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
            Button(search.open ? previewText("Close", "Згорнути") : previewText("Review matches", "Переглянути збіги")) { search.open.toggle() }
        }
        if search.open {
            quiet(previewText("The album saw a face like one in your family, but it is not sure. Click a photo to see it large, and tick those that belong in the album. They wait there in Sort imports. All others stay on this Mac.",
                              "Альбом побачив обличчя, схоже на когось із вашої родини, але не впевнений. Натисніть фото, щоб побачити його великим, і позначте ті, які мають бути в альбомі. Там вони чекатимуть у розділі «Розібрати імпорт». Решта залишиться на цьому Mac."))
            Slider(value: $display.width, in: 155...335) {
                Text(previewText("Photo size", "Розмір фото"))
            }.frame(maxWidth: 310)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: display.width), alignment: .leading)], alignment: .leading, spacing: 10) {
                ForEach(search.unsure, id: \.self) { id in choice(id) }
            }
            .sheet(isPresented: Binding(get: { search.large != nil }, set: { if !$0 { search.large = nil } })) {
                if let id = search.large { FamilyPhoto(search: $search, id: id) { picture($0, true, display.width) } }
            }
        }
    }

    private func choice(_ id: String) -> some View {
        let chosen = search.chosen.contains(id)
        return Button { search.large = id } label: {
            picture(id, false, display.width).overlay { RoundedRectangle(cornerRadius: 8).strokeBorder(wizardAccent, lineWidth: chosen ? 4 : 0) }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(previewText("Photo that perhaps shows your family. See it large", "Фото, на якому, можливо, ваша родина. Показати великим"))
        .overlay(alignment: .topTrailing) {
            Button { search.choose(id) } label: {
                Image(systemName: chosen ? "checkmark.circle.fill" : "circle").symbolRenderingMode(.palette)
                    .foregroundStyle(.white, wizardAccent).font(.title)
                    .background(.black.opacity(chosen ? 0 : 0.35), in: Circle()).padding(6).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(FamilyPhoto<EmptyView>.belongs)
            .accessibilityAddTraits(chosen ? .isSelected : [])
        }
    }
}

/// One of the photos on which the album is not sure, as large as the window allows. The arrow keys go on, the space bar ticks.
struct FamilyPhoto<Picture: View>: View {
    @Binding var search: FamilySearch
    let id: String
    @ViewBuilder let picture: (String) -> Picture

    static var belongs: String { previewText("Belongs in the album", "Має бути в альбомі") }

    var body: some View {
        let number = (search.unsure.firstIndex(of: id) ?? 0) + 1
        VStack(spacing: 14) {
            HStack {
                Text(previewText("\(number.formatted()) of \(search.unsure.count.formatted())", "\(number.formatted()) із \(search.unsure.count.formatted())")).monospacedDigit()
                Text(previewText("Chosen: \(search.chosen.count.formatted())", "Вибрано: \(search.chosen.count.formatted())")).foregroundStyle(wizardMuted)
                Spacer()
                Button(previewText("Close", "Згорнути")) { search.large = nil }.keyboardShortcut(.cancelAction)
            }
            picture(id).id(id).frame(maxWidth: .infinity, maxHeight: .infinity)
            HStack {
                go(-1, previewText("Previous", "Попереднє"), .leftArrow)
                Spacer()
                Toggle(Self.belongs, isOn: Binding(get: { search.chosen.contains(id) }, set: { _ in search.choose(id) }))
                    .font(.headline).keyboardShortcut(.space, modifiers: [])
                Spacer()
                go(1, previewText("Next", "Наступне"), .rightArrow)
            }
        }
        .padding(20).frame(width: 880, height: 640)
    }

    private func go(_ step: Int, _ title: String, _ key: KeyEquivalent) -> some View {
        let next = search.beside(id, step)
        return Button(title) { if let next { search.large = next } }.disabled(next == nil).keyboardShortcut(key, modifiers: [])
    }
}

@MainActor
final class LargePicture: ObservableObject {
    @Published var image: NSImage?
    @Published var missing = false
}

/// A photo without its edges cut off. Downloaded only when the search may use iCloud.
struct LocalPhoto: View {
    let id: String
    var cloud = false
    var takeout: TakeoutLibrary?
    var includingArchived = false
    @StateObject private var shown = LargePicture()

    var body: some View {
        ZStack {
            if let image = shown.image ?? LocalThumbnail.drawn?(id) { Image(nsImage: image).resizable().scaledToFit() }
            else if shown.missing { Text(previewText("Photos has no picture of this photo on this Mac now.", "Програма «Фотографії» зараз не має цього фото на цьому Mac.")).foregroundStyle(wizardMuted) }
            else { ProgressView() }
        }
        .onAppear {
            guard LocalThumbnail.drawn == nil else { return }
            if let takeout {
                Task {
                    let picture = await Task.detached { try? takeout.thumbnail(id, size: 1800, includingArchived: includingArchived) }.value
                    if let picture { shown.image = NSImage(cgImage: picture, size: .zero) }
                    else { shown.missing = true }
                }
                return
            }
            guard let asset = SourceLibrary.visibleAsset(id) else { shown.missing = true; return }
            let options = PHImageRequestOptions()
            options.isNetworkAccessAllowed = cloud
            // First the small one at once, then the sharp one.
            options.deliveryMode = .opportunistic
            PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: 1800, height: 1800), contentMode: .aspectFit, options: options) { item, info in
                let last = (info?[PHImageResultIsDegradedKey] as? Bool) != true
                DispatchQueue.main.async {
                    if let item { shown.image = item } else if last, shown.image == nil { shown.missing = true }
                }
            }
        }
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
        FamilySearchNote(integrated: model.showsReview, search: Binding(get: { model.search ?? FamilySearch() }, set: { if model.search != nil { model.search = $0 } }),
                         turn: model.searchFamily, look: model.searchWhole, load: model.searchCloud) { id, large, side in
            let cloud = model.search?.fromCloud == true
            if large { LocalPhoto(id: id, cloud: cloud) }
            else { LocalThumbnail(id: id, since: nil, takeout: model.source?.takeout, includingArchived: model.policy.includesArchived, side: side, cloud: cloud) }
        }
    }
}
