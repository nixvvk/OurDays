import AlbumCore
import SwiftUI
import Photos

#if !WIZARD_CHECKS
@main
#endif
struct OurDaysApp: App {
    @StateObject private var wizard = Wizard()

    var body: some Scene {
        Window("Our Days", id: "import") {
            WizardView(model: wizard)
                .onAppear {
                    NSApp.setActivationPolicy(.regular)
                    NSApp.activate(ignoringOtherApps: true)
                    if CommandLine.arguments.contains("--library-check") {
                        Task { await wizard.connect(checkOnly: true) }
                    }
                    if CommandLine.arguments.contains("--demo") { wizard.sample() }
                    #if DEBUG
                    if CommandLine.arguments.contains("--verify-demo") {
                        Task { await verifyDemo(wizard) }
                    }
                    #endif
                }
        }
        .defaultSize(width: 1000, height: 714)
        .windowResizability(.contentMinSize)
        .commands { CommandGroup(replacing: .newItem) {} }
    }
}

private func adaptive(_ light: (CGFloat, CGFloat, CGFloat), _ dark: (CGFloat, CGFloat, CGFloat)) -> Color {
    Color(nsColor: NSColor(name: nil) { appearance in
        let rgb = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
        return NSColor(srgbRed: rgb.0, green: rgb.1, blue: rgb.2, alpha: 1)
    })
}

private let sidebarFill = Color(red: 0.09, green: 0.23, blue: 0.21)
private let ink = adaptive((0.09, 0.23, 0.21), (0.90, 0.95, 0.92))
let wizardAccent = adaptive((0.035, 0.39, 0.31), (0.51, 0.85, 0.73))
private let pine = wizardAccent
let wizardMuted = adaptive((0.28, 0.37, 0.35), (0.72, 0.80, 0.77))
private let muted = wizardMuted
let wizardWarning = adaptive((0.65, 0.24, 0.1), (1.0, 0.66, 0.48))
private let rust = wizardWarning
private let paper = adaptive((0.995, 0.99, 0.965), (0.09, 0.12, 0.12))

extension Stage {
    var label: String {
        switch self {
        case .start: previewText(rawValue, "Медіатека")
        case .people: previewText(rawValue, "Люди")
        case .rules: previewText(rawValue, "Правила")
        case .preview: previewText(rawValue, "Перегляд")
        case .result: previewText(rawValue, "Локальні копії")
        }
    }
}

extension Rule {
    var label: String {
        switch self {
        case .include: previewText(rawValue, "Додати")
        case .withOthers: previewText(rawValue, "Лише разом")
        case .neutral: previewText(rawValue, "Без правил")
        case .exclude: previewText(rawValue, "Виключити")
        }
    }
}

struct ClassicWizardView: View {
    @ObservedObject var model: Wizard
    let guided: Bool

    var body: some View {
        HStack(spacing: 0) {
            if !guided { sidebar }
            VStack(alignment: .leading, spacing: 18) {
                HStack {
                    if guided {
                        ImportStatus(model: model)
                    } else {
                        Text(model.stage == .result ? (model.sending == nil ? previewText("LOCAL PREPARATION", "ЛОКАЛЬНА ПІДГОТОВКА") : previewText("ALBUM IMPORT", "ІМПОРТ ДО АЛЬБОМУ")) : previewText("STEP \(model.stage.number) OF \(Stage.steps.count)", "КРОК \(model.stage.number) ІЗ \(Stage.steps.count)"))
                            .tracking(1.7).font(.caption.bold()).foregroundStyle(rust)
                    }
                    Spacer()
                    if model.stage != .start {
                        Label(model.demo ? previewText("Demo · fictional library", "Демо · вигадана медіатека") : model.fileSource == nil && model.source?.takeout == nil ? previewText("Apple Photos · this Mac", "Фото Apple · цей Mac") : model.plainFolder ? previewText("Local folder", "Локальна папка") : "Google Photos Takeout",
                              systemImage: model.demo ? "sparkles" : "photo.on.rectangle")
                            .foregroundStyle(muted)
                    }
                }
                if !model.busy && !model.looking && !model.exporting && model.history.unfinished {
                    HStack {
                        if model.history.processingOnAlbum, let store = model.store {
                            Button(previewText("Check import progress", "Перевірити стан імпорту")) { model.checkLastImport(store) }
                        } else {
                            Text(previewText("An import is unfinished.", "Є незавершений імпорт."))
                        }
                        Button(previewText("Set aside this import…", "Відкласти цей імпорт…")) {
                            model.confirmSetAside()
                        }.disabled(model.connecting || model.comparing)
                    }.foregroundStyle(ink)
                }
                if model.busy || model.looking {
                    Spacer()
                    if !model.readingExport.isEmpty {
                        ProgressView(model.readingExport)
                        Button(previewText("Stop", "Зупинити")) { model.exportTask?.cancel() }
                    } else { LibraryProgress(wait: model.libraryWait, looking: model.looking) }
                    Spacer()
                } else if let problem = model.refused {
                    ScrollView { VStack(alignment: .leading, spacing: 18) { NotSentPage(model: model, problem: problem) }.frame(maxWidth: .infinity, alignment: .leading) }
                    Divider()
                    Button(previewText("Start over", "Почати спочатку")) { model.reset() }.buttonStyle(.plain).controlSize(.large).disabled(model.connecting)
                } else {
                    if (model.stage == .people || model.stage == .preview), model.library.pendingIndexCount > 0 {
                        let count = model.library.pendingIndexCount
                        note(previewText(
                            count == 1 ? "1 photo is still being prepared by Photos. Try again later."
                                : "\(count) photos are still being prepared by Photos. Try again later.",
                            "Програма «Фотографії» ще обробляє \(count) фото. Спробуйте пізніше."))
                    }
                    switch model.stage {
                    case .start: ScrollView {
                        VStack(alignment: .leading, spacing: 18) {
                            if model.showsGreeting, let greeting = model.greeting { GreetingPage(model: model, greeting: greeting) } else { start }
                        }
                    }.task(id: model.chosenLibrary) { await model.greet(model.chosenLibrary ?? LibraryChoice.suggestion()) }
                    case .people:
                        if model.mediaImport { MediaPicker(model: model) }
                        if model.choosingMedia { Spacer(minLength: 0) }
                        else if model.issues.isEmpty && (model.plainFolder || (model.source?.takeout != nil && model.library.people.isEmpty)) {
                            ScrollView { VStack(alignment: .leading, spacing: 16) { folderSelection } }
                        } else if model.issues.isEmpty { people }
                        else { CardRepairView(model: model) }
                    case .rules: ScrollViewReader { page in
                        ScrollView {
                            VStack(alignment: .leading, spacing: 16) {
                                if model.videoOnly || (guided && model.mediaImport) { MediaPicker(model: model) }
                                if model.mediaImport { VideoRules(model: model) }
                                if !model.videoOnly { rules() }
                            }
                        }.onChange(of: model.videoPlace) { _, place in
                            guard let place else { return }
                            withAnimation { page.scrollTo(place, anchor: .center) }
                            model.videoPlace = nil
                        }
                    }
                    case .preview: ScrollView {
                        VStack(alignment: .leading, spacing: 16) {
                            if model.returning { NewPreview(model: model) { allPreview } } else { allPreview }
                        }
                    }
                    case .result:
                        if let progress = model.sending { ScrollView { AlbumResult(model: model, progress: progress) } }
                        else { result }
                    }
                    if model.stage != .people { Spacer(minLength: 0) }
                    Divider()
                    footer.disabled(model.connecting)
                }
            }
            .padding(.horizontal, 34).padding(.vertical, 26)
            .foregroundStyle(ink)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .font(.system(size: 14))
        .frame(minWidth: 928, minHeight: 678)
        .background(paper).tint(pine)
        .sheet(isPresented: Binding(get: { model.check != nil }, set: { if !$0 { model.check = nil } })) {
            if let report = model.check {
                VStack(alignment: .leading, spacing: 15) {
                    Text(previewText("Library check", "Перевірка медіатеки")).font(.title2.bold())
                    Text(report.failedCheck == 0 ? previewText("Counts only. A value of −1 means unavailable.", "Лише кількість. Значення −1 означає, що даних немає.") :
                         previewText("Check failed at ", "Помилка під час перевірки етапу ") + String(report.failedCheck) + " · " + previewText(["", "read-only open", "face keys", "assets", "cards", "groups", "Photos access", "local availability"][report.failedCheck], ["", "відкриття лише для читання", "ідентифікатори облич", "файли", "картки", "групи", "доступ до фото", "локальна доступність"][report.failedCheck]))
                    ScrollView {
                        Text(String(decoding: report.json, as: UTF8.self))
                            .font(.system(.body, design: .monospaced)).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    if let progress = model.availabilityProgress {
                        HStack {
                            ProgressView().controlSize(.small)
                            Text(progress)
                            Button(previewText("Stop", "Зупинити")) { model.probe?.cancel() }
                        }
                    } else if report.failedCheck == 0 && report.checkedStills < 0 {
                        Text(previewText("Optional check reads each visible still locally. It may take a long time. No downloads or exports.", "Додаткова перевірка читає всі видимі фото на цьому Mac. Це може тривати довго. Без завантаження й експорту.")).font(.callout)
                        Button(previewText("Check which photos need iCloud", "Які фото потрібно завантажити з iCloud")) {
                            Task { await model.measureAvailability() }
                        }
                    }
                    HStack {
                        Button(previewText("Close", "Закрити")) { model.check = nil }
                        Spacer()
                        Button(previewText("Save numbers…", "Зберегти показники…")) {
                            let panel = NSSavePanel()
                            panel.nameFieldStringValue = "OurDays-Check.json"
                            if panel.runModal() == .OK, let url = panel.url {
                                do { try report.json.write(to: url, options: .atomic) }
                                catch { model.check = nil; model.message = previewText("Could not save the report.", "Не вдалося зберегти звіт.") }
                            }
                        }
                    }
                    .disabled(model.availabilityProgress != nil)
                }.padding(24).frame(width: 475, height: 595)
                .interactiveDismissDisabled(model.availabilityProgress != nil)
            }
        }
        .alert("Our Days", isPresented: Binding(get: { model.message != nil },
                set: { if !$0 { model.message = nil } })) {
            Button("OK") { model.message = nil }
        } message: { Text(model.message ?? "") }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Our Days", systemImage: "rectangle.stack.fill")
                .font(.system(size: 24, weight: .semibold, design: .serif))
                .padding(.bottom, 30)
            ForEach(Stage.steps, id: \.self) { item in
                let current = item == model.stage
                let complete = item.number < model.stage.number
                HStack(spacing: 12) {
                    Image(systemName: complete ? "checkmark.circle.fill" : "\(item.number).circle")
                        .font(.title2)
                    Text(item.label).fontWeight(current ? .semibold : .regular)
                }
                .foregroundStyle(.white.opacity(current ? 1 : 0.76))
                .padding(11).frame(maxWidth: .infinity, alignment: .leading)
                .background(.white.opacity(current ? 0.13 : 0), in: RoundedRectangle(cornerRadius: 11))
            }
            Spacer()
            Image(systemName: "lock.shield").font(.title2)
            Text(previewText("Local by design", "Усе на цьому Mac")).fontWeight(.semibold)
            Text(previewText("Rules and import history stay on this Mac. Preview saves your choices.", "Правила й історія імпорту зберігаються на цьому Mac. Перегляд зберігає ваш вибір."))
                .font(.callout).foregroundStyle(.white.opacity(0.8)).fixedSize(horizontal: false, vertical: true)
            if model.sendsFor != nil || model.showsGreeting {
                Text(previewText("The album also keeps up to which day your photos are in it, and for whom you chose them.",
                                 "Альбом також зберігає, до якого дня в ньому є ваші фото й для кого ви їх вибрали."))
                    .font(.callout).foregroundStyle(.white.opacity(0.8)).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(24).frame(width: 222).frame(maxHeight: .infinity)
        .foregroundStyle(.white).background(sidebarFill)
    }

    @ViewBuilder private var allPreview: some View {
        if !model.returning { VideoCheckNote(model: model) }
        if let videos = model.videos { VideoSummary(preview: videos, files: model.fileVideos, model: model) }
        if !model.videoOnly { preview }
    }

    private func title(_ text: String, _ detail: String) -> some View {
        PageTitle(text, detail)
    }

    private func note(_ text: String, warning: Bool = false) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: warning ? "exclamationmark.triangle" : "info.circle")
            Text(text).fixedSize(horizontal: false, vertical: true)
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .foregroundStyle(warning ? rust : ink).background((warning ? rust : pine).opacity(0.07),
                                                         in: RoundedRectangle(cornerRadius: 12))
    }

    private var start: some View {
        Group {
            title(previewText("Choose what to share.", "Чим поділитися?"),
                  previewText("Start with a folder, Apple Photos or Google Takeout. Preview before sending.",
                              "Виберіть папку, Фото Apple або Google Takeout. Перегляньте фото перед надсиланням."))
            if let recent = HistoryFile.recent() {
                Button(previewText("Check last import", "Перевірити останній імпорт")) {
                    model.checkLastImport(recent)
                }.buttonStyle(.borderedProminent)
            }
            Button { Task { await model.chooseTakeout(photoFolder: true) } } label: {
                Label(previewText("Choose photo folder…", "Вибрати папку з фото…"), systemImage: "folder")
            }.controlSize(.large)
            Text(previewText("Photos on this Mac or a connected drive, including subfolders. No names or export files needed.",
                             "Фото на цьому Mac чи під’єднаному диску, включно з вкладеними папками. Імена та файли експорту не потрібні."))
                .font(.callout).foregroundStyle(muted)
            LibraryChoiceView(model: model)
            DisclosureGroup("Google Photos Takeout") {
                VStack(alignment: .leading) {
                    Text(previewText("A new export starts with fresh choices. Check Keep out again before sending.",
                                     "У новому експорті вибір починається заново. Перед надсиланням ще раз перевірте виключення."))
                        .font(.callout).foregroundStyle(muted)
                    Picker(previewText("Time zone for dates without camera time", "Часовий пояс для дат без часу камери"),
                           selection: $model.takeoutZone) {
                        ForEach(TimeZone.knownTimeZoneIdentifiers, id: \.self) { Text($0) }
                    }
                    HStack {
                        Button(previewText("Choose ZIP parts…", "Вибрати ZIP-файли…")) {
                            Task { await model.chooseTakeout(archives: true) }
                        }
                        Button(previewText("Choose Takeout folder…", "Вибрати папку Takeout…")) {
                            Task { await model.chooseTakeout() }
                        }
                    }
                }
            }
            Label(previewText("Try the demo to practice without library access.", "Спробуйте демоверсію без доступу до медіатеки."), systemImage: "sparkles")
            Label(previewText("Connect your home album in Rules, or save private copies on this Mac.", "Під’єднайте домашній альбом у розділі «Правила» або збережіть копії на цьому Mac."), systemImage: "folder")
            note(previewText("The Apple Photos reader is experimental. Library check tests whether your People cards can be read on this Mac.", "Зчитування з Фото Apple є експериментальним. Перевірте, чи доступні на цьому Mac картки людей."))
        }
    }

    private var petOption: some View {
        VStack(alignment: .leading, spacing: 4) {
            Toggle(previewText("My pets", "Мої тварини"), isOn: $model.policy.includePets)
            Text(previewText(
                "Choose Include on each pet’s card. Named pets count together as one participant. No image search is needed.",
                "Виберіть «Додати» на картці кожної тварини. Усі вибрані тварини разом рахуються як один учасник. Пошук за зображенням не потрібен."))
                .font(.callout).foregroundStyle(muted).fixedSize(horizontal: false, vertical: true)
            if model.stage == .rules || model.selectedCards.isEmpty {
                Toggle(previewText("Also look for other dogs and cats", "Також шукати інших собак і котів"),
                       isOn: Binding(get: { model.policy.scansPets },
                                     set: { model.policy.scanForPets = $0 ? true : nil }))
                if model.policy.scansPets {
                    let n = model.plan.petCandidates.formatted()
                    Text(previewText(
                        "Preview will check \(n) photos on this Mac. Other people’s pets may appear. Only an administrator can add these extra matches to the album.",
                        "Під час перегляду Mac перевірить \(n) фото. Серед них можуть бути чужі тварини. Лише адміністратор зможе додати ці збіги до альбому."))
                        .font(.callout).foregroundStyle(muted).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    @ViewBuilder private var petProgress: some View {
        if model.scanningPets {
            HStack {
                ProgressView().controlSize(.small)
                Text(model.petStatus)
                Spacer()
                Button(previewText("Skip search", "Пропустити пошук")) { model.skipPetSearch() }
            }
        } else if model.policy.scansPets {
            if model.plan.petReviews > 0 {
                total(previewText("Extra pet matches for admin review", "Додаткові збіги для перевірки адміністратором"), model.plan.petReviews)
                Button(previewText("Leave out extra matches", "Пропустити додаткові збіги")) { model.skipPetSearch() }
                    .disabled(model.comparing)
            }
            if model.plan.petCandidates > 0 {
                total(previewText("Pet previews unavailable", "Недоступні мініатюри"), model.plan.petCandidates)
            }
        }
    }

    private func googleKind(_ person: Person) -> some View {
        let human = previewText("Person", "Людина")
        let pet = previewText("Pet", "Тварина")
        let unknown = previewText("Type?", "Хто це?")
        let kind = model.policy.takeoutKinds?[person.id]
        return Menu(kind.map { $0 ? pet : human } ?? unknown) {
            Button(human) { model.setGoogleKind(person.id, pet: false) }
            Button(pet) { model.setGoogleKind(person.id, pet: true) }
            Button(unknown) { model.setGoogleKind(person.id, pet: nil) }
        }.frame(width: 92).disabled(model.history.unfinished)
    }

    @ViewBuilder private var recognitionOption: some View {
        Toggle(previewText("Include photos without names", "Додати фото без імен"), isOn: model.includeUnlabelled)
        Text(previewText("The album checks these photos privately. Photos that meet your minimum after recognition can join the family album. The rest wait in Sort imports.",
                         "Альбом перевірить ці фото приватно. До родинного альбому можуть потрапити фото, на яких розпізнано потрібну кількість людей. Решта чекатимуть у розділі «Розібрати імпорт»."))
            .foregroundStyle(muted)
    }

    @ViewBuilder private var folderSelection: some View {
        title(previewText("Photos without names", "Фото без імен"),
              previewText("You can continue without picking anyone.", "Можна продовжити без вибору людей."))
        if let export = model.source?.takeout {
            total(previewText("Photos found", "Знайдено фото"), model.library.shots.count)
            total(previewText("Exact copies combined", "Об’єднано точних копій"), export.copies)
            total(previewText("Unreadable or oversized images", "Нечитабельні або завеликі зображення"), export.totals.skippedFiles)
            if let issue = export.transferIssue(for: model.policy) { note(issue.localizedDescription, warning: true) }
            if !model.plainFolder && export.totals.unreadable + export.conflicts > 0 {
                note(previewText("Pictures with uncertain Google data stay out. For ordinary photos without JSON, start over and choose a photo folder.",
                                 "Фото з непевними даними Google буде пропущено. Для звичайних фото без JSON почніть спочатку й виберіть папку з фото."), warning: true)
            }
        }
        recognitionOption
        if !model.plainFolder { unnamedPeople }
    }

    private var people: some View {
        Group {
            title(previewText("Who should be in the album?", "Кого додати до альбому?"),
                  previewText("Only together requires another selected person or an allowed pet. Keep out always skips the whole photo.",
                              "«Лише разом» потребує ще однієї вибраної людини або дозволеної тварини. «Виключити» завжди виключає весь знімок."))
            if let export = model.source?.takeout {
                if let issue = export.transferIssue(for: model.policy) {
                    note(issue.localizedDescription, warning: true)
                }
                Text(previewText("Exact copies combined: ", "Об'єднано точних копій: ") + String(export.copies))
                if export.totals.unreadable + export.conflicts > 0 {
                    note(previewText("Skipped photos with missing, conflicting or unreadable Google data. Check the JSON files and refresh.",
                                     "Фото з відсутніми, суперечливими або нечитабельними даними Google пропущено. Перевірте файли JSON та оновіть список."), warning: true)
                }
                if model.policy.includePets {
                    note(previewText("For a Google label, choose Pet and Include to add that pet by name.",
                                     "Для позначки Google виберіть «Тварина» й «Додати», щоб вибрати тварину за іменем."))
                }
                if export.totals.unlabelled > 0 { recognitionOption }
            }
            if !model.demo { petOption }
            HStack {
                TextField(previewText("Find a person", "Знайти людину"), text: $model.query).textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 260)
                Spacer()
                Button(previewText("Include all", "Додати всіх")) { model.includeAllShown() }
                if model.demo { Button(previewText("Select sample family", "Вибрати родину з прикладу")) { model.selectExamples() } }
                Button(previewText("Refresh", "Оновити")) { Task { await model.refresh() } }
            }
            if !model.demo || !model.refreshed { unnamedPeople }
            if model.participantCount < model.policy.minimum && model.policy.minimum > 1 && !model.wantsUnlabelled {
                note(cardText("Choose another person or change the minimum in Rules.",
                              "Виберіть ще одну людину або змініть мінімум у правилах."), warning: true)
            }
            let new = model.shown.filter { model.newcomers.contains($0.id) }.map(\.name)
            if !new.isEmpty {
                note(previewText("New in your library: \(new.joined(separator: ", ")). Choose a rule, then continue.",
                                 "Нові люди у вашій медіатеці: \(new.joined(separator: ", ")). Виберіть правило й натисніть «Далі»."), warning: true)
            }
            if model.plan.paused {
                note(previewText("A saved card could not be verified. Refresh or start over before continuing.", "Не вдалося перевірити збережену картку. Оновіть список або почніть спочатку."), warning: true)
            } else if model.refreshed {
                Text(previewText("List refreshed. Check new names and choose Keep out where needed.", "Список оновлено. Перевірте нові імена й за потреби виберіть «Виключити».")).foregroundStyle(pine)
            }
            ScrollView {
                LazyVStack(spacing: 0) {
                    ForEach(model.shown) { person in
                        HStack {
                            if model.source?.takeout != nil {
                                googleKind(person)
                            }
                            PersonRow(person: person, count: model.library.counts[person.id] ?? 0,
                                      skippedOnly: model.source?.takeout != nil && model.library.counts[person.id] == nil,
                                      ambiguous: model.shown.contains { $0.id != person.id && $0.name == person.name },
                                      role: model.role(person))
                        }
                        Divider()
                    }
                    if !model.demo && model.query.isEmpty {
                        let groups = model.library.people.filter(\.unnamed)
                        if !groups.isEmpty {
                            Button(model.groupsShown == 0 ? previewText("Review largest unnamed groups", "Переглянути найбільші групи без імен") : previewText("Hide unnamed groups", "Сховати групи без імен")) {
                                model.groupsShown = model.groupsShown == 0 ? 20 : 0
                            }.padding(.vertical, 8)
                            if model.groupsShown > 0 {
                                Text(previewText("Choose Include to match a group to an album member. Nobody we need leaves other matches unchanged. Crops stay on screen.", "Виберіть «Додати», щоб пов’язати групу з людиною в альбомі. «Ніхто з наших» залишає інші збіги без змін. Фрагменти фото залишаються на екрані.")).foregroundStyle(muted)
                                ForEach(groups.prefix(model.groupsShown)) { person in
                                    HStack {
                                        if let crop = model.library.crops.example(for: person.id, since: model.policy.startDate) {
                                            LocalThumbnail(id: crop.id, region: crop.region, since: nil).id(crop.id + person.id)
                                        } else {
                                            Image(systemName: "person.crop.circle.badge.questionmark").frame(width: 72)
                                        }
                                        PersonRow(person: person, count: model.library.counts[person.id] ?? 0,
                                                  ambiguous: true, role: model.role(person))
                                    }
                                    Divider()
                                }
                                if groups.count > model.groupsShown {
                                    Button(previewText("Show 20 more", "Показати ще 20")) { model.groupsShown += 20 }
                                }
                            }
                        }
                    }
                    if model.shown.isEmpty && model.library.people.isEmpty { Text(previewText("No matches. Check the name in Photos.", "Збігів немає. Перевірте ім’я у програмі «Фотографії».")).padding() }
                }
            }
            HStack {
                Text(previewText("\(model.policy.included.count) included", "Додано \(model.policy.included.count)")).foregroundStyle(pine)
                Text(previewText("·  \(model.policy.blocked.count) kept out", "·  Виключено \(model.policy.blocked.count)")).foregroundStyle(rust)
                Spacer()
                Text(previewText("\(model.plan.ready.count) matching photos", "Знайдено фото · \(model.plan.ready.count)") + model.chosenDays).bold()
                    .help(previewText("You can change the dates in Rules.", "Дати можна змінити у «Правилах»."))
            }.monospacedDigit()
        }
    }

    /// Not a question: who is kept out is chosen on this page, and this says what the page cannot know.
    private var unnamedPeople: some View {
        let missed = previewText("A person without a name may be missing from this list.", "Людини без імені може не бути в цьому списку.")
        let how = model.demo
            ? previewText("In Photos you would name them first. Press Refresh to see Taylor appear, then choose Keep out.",
                          "У «Фотографіях» спершу треба було б додати ім’я. Натисніть «Оновити», щоб з’явилося ім’я Taylor, і виберіть «Виключити».")
            : model.source?.takeout == nil
            ? previewText("To keep somebody out, name them in Photos (View → Show Face Names), press Refresh and choose Keep out.",
                          "Щоб виключити когось, додайте ім’я у «Фотографіях» («Перегляд → Показати імена облич»), натисніть «Оновити» й виберіть «Виключити».")
            : previewText("To keep somebody out, name them in Google Photos, make a new export and start over with it.",
                          "Щоб виключити когось, додайте ім’я в Google Фото, створіть новий експорт і почніть спочатку з ним.")
        return Text(missed + " " + how).foregroundStyle(muted).fixedSize(horizontal: false, vertical: true)
    }

    func rules(compact: Bool = false) -> some View {
        Group {
            if !compact { title(previewText("Choose your rules.", "Виберіть правила."), previewText("Apply these settings to this run. Hidden photos stay out.", "Ці параметри діють для поточного імпорту. Приховані фото пропускаються.")) }
            Picker(previewText("Included people per photo", "Скільки вибраних людей має бути на фото"), selection: $model.policy.minimum) {
                Text(cardText("At least one", "Принаймні одна")).tag(1)
                Text(cardText("At least two", "Принаймні дві")).tag(2).disabled(model.participantCount < 2 && !model.wantsUnlabelled)
            }.fixedSize()
            if model.wantsUnlabelled && model.policy.minimum == 2 && model.album == nil {
                note(previewText("Connect to check whether the album can apply “At least two” to photos without names.",
                                 "Під’єднайтеся, щоб перевірити, чи підтримує альбом правило «Принаймні дві» для фото без імен."))
            } else if model.wantsUnlabelled && model.policy.minimum == 2 && !model.acceptsUnlabelled {
                note(previewText("This album can’t apply “At least two” to photos without names yet, so they won’t be sent.",
                                 "Цей альбом поки не підтримує правило «Принаймні дві» для фото без імен, тому їх не буде надіслано."), warning: true)
            } else if model.policy.minimum > model.participantCount && model.policy.minimum > 1 && !model.acceptsUnlabelled {
                note(cardText("You chose at least two people. Choose At least one here or go back to include another person.",
                              "Ви вибрали щонайменше двох людей. Виберіть «Принаймні одна» або поверніться й додайте ще одну людину."), warning: true)
            }
            if !model.demo && !compact {
                ImportDates(model: model)
            }
            if model.policy.minimum > 1 {
                Text(previewText("At least two already applies Only together to everyone.",
                                 "Правило «Принаймні дві» вже застосовує «Лише разом» до всіх."))
                    .font(.callout).foregroundStyle(muted)
            }
            Toggle(model.source?.takeout == nil ? previewText("Skip screenshots", "Пропускати знімки екрана") :
                   previewText("Skip screenshots by filename", "Пропускати знімки екрана за назвою файлу"),
                   isOn: .constant(true)).disabled(true)
            if !model.demo && !model.plainFolder { petOption }
            if !model.plainFolder { Toggle(previewText("Only include favorites", "Лише улюблені"), isOn: $model.policy.favoritesOnly) }
            if !model.demo && model.source?.takeout == nil {
                Toggle(previewText("Allow iCloud downloads for the optional search, local copies and sending",
                                   "Дозволити завантаження з iCloud для додаткового пошуку, локальних копій і надсилання"), isOn: $model.download)
                Text(previewText("If off, any unavailable images are skipped and counted.", "Якщо вимкнено, недоступні фото буде пропущено й пораховано.")).foregroundStyle(muted)
            }
            if !model.demo && !compact { Divider(); AlbumConnection(model: model) }
            if model.acceptsUnlabelled || model.sendsNameless, let album = model.album, album.unlabelledImport == true, album.faceReader != true {
                note(previewText("Automatic face checks are unavailable. Photos without names will wait for you in Sort imports.",
                                 "Автоматична перевірка облич недоступна. Фото без імен чекатимуть на вас у розділі «Розібрати імпорт»."), warning: true)
            }
            note(model.demo ? previewText("The demo simulates private review and duplicate detection. No images will be written.", "Демоверсія імітує приватну перевірку й пошук дублікатів. Фото не записуються.") :
                 previewText("This Mac does not screen documents or sensitive content. Review your selection before sharing.", "Цей Mac не перевіряє наявність документів і приватних матеріалів. Перегляньте вибрані фото, перш ніж ділитися ними."), warning: !model.demo)
        }
    }

    private func total(_ label: String, _ count: Int) -> some View {
        HStack { Text(label); Spacer(); Text(count, format: .number).monospacedDigit().bold() }
    }

    private var comparisonPanel: some View {
        let count = model.plan.ready.count
        let matches = model.comparison?.count(at: model.address)
        return VStack(alignment: .leading, spacing: 9) {
            if model.history.takeoutSelection != nil {
                total(previewText("Selected for this unfinished import", "Вибрано для цього незавершеного імпорту"), model.toSend.count)
                Text(previewText("Resume checks only your previous selection. To compare other files, set this import aside.",
                                 "Продовження перевірить лише попередній вибір. Щоб порівняти інші файли, відкладіть цей імпорт."))
            } else if !model.repeatCheck.checked.isEmpty {
                total(previewText("Exact matches skipped", "Пропущено точних збігів"), model.repeatCheck.matches.count)
                total(previewText("Set aside for review", "Відкладено для перевірки"), model.repeatCheck.disputed.count)
                total(previewText("Still to check", "Залишилось перевірити"), count - model.repeatCheck.checked.count)
                total(previewText("Unverified files to send", "Непідтверджені файли до надсилання"), model.toSend.count)
                if model.uncheckedFiles > 0 {
                    Text(previewText("Finish the check to avoid sending repeats. Sending now asks for confirmation.", "Завершіть перевірку, щоб уникнути повторів. Надсилання зараз потребує підтвердження."))
                }
            } else {
                if let matches {
                    total(previewText("Known to this album from this library", "Альбом уже отримав із цієї медіатеки"), matches)
                    total(previewText("No matching import record", "Без запису про попередній імпорт"), count - matches)
                } else {
                    Label(model.comparisonFailed
                        ? previewText("Check incomplete. Retry or reconnect in Rules.", "Перевірку не завершено. Повторіть або під’єднайтесь у правилах.")
                        : previewText("Not checked yet", "Ще не перевірено"), systemImage: "info.circle").bold()
                }
                total(previewText("Still to check", "Залишилось перевірити"), matches == nil ? count : 0)
                Text(previewText("This checks import records, including photos held for review. A new Mac or an older export may have no matching records even when the photos are in the album.",
                                 "Перевіряються записи імпорту, зокрема фото на розгляді. На новому Mac або після давнього експорту записів може не бути, навіть якщо фото вже в альбомі."))
                if model.comparing {
                    HStack {
                        ProgressView().controlSize(.small)
                        Button(previewText("Stop checking", "Зупинити перевірку")) { model.clearComparison() }
                    }
                } else if matches == nil {
                    Text(previewText("Check shares library and photo IDs and edit dates only. No pictures are sent.",
                                     "Для перевірки надсилаються лише ідентифікатори медіатеки й фото та дати змін. Зображення залишаються на Mac."))
                    Button(previewText("Check this album", "Перевірити альбом")) { model.compareOnly() }
                }
            }
            if model.source?.takeout != nil {
                if model.album?.updateModes?.contains("exact") == true && model.address.hasPrefix("https://")
                    && model.album?.canCheckNames == true {
                    Text(previewText("Imported before? Sign in below and choose exact comparison. Matching files stay on this Mac. Approve name changes separately.",
                                     "Вже імпортували? Увійдіть нижче й виберіть точне порівняння. Файли зі збігами залишаться на Mac. Зміни імен підтвердьте окремо."))
                } else {
                    Text(previewText("Exact comparison is unavailable. The number of repeats from other computers is unknown.",
                                     "Точне порівняння недоступне. Кількість повторів з інших комп’ютерів невідома."))
                }
            }
            if model.mapped, let album = model.album, album.canCheckNames, let source = model.source,
               model.address.hasPrefix("https://"), !model.comparing {
                Button(previewText("Check for changes…","Перевірити зміни…")) { model.checkingNames = true }
                    .disabled(!model.mapped || !model.allowed || !model.reviewed)
                    .disabled(model.history.unfinished)
                    .sheet(isPresented:$model.checkingNames, onDismiss: model.clearComparison) {
                        NameReviewSheet(source:source,history:model.history,album:album,
                                        people:model.library.people,shots:model.plan.ready,repeatCheck:$model.repeatCheck)
                    }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(14).background(pine.opacity(0.06), in: RoundedRectangle(cornerRadius: 12))
    }

    private var preview: some View {
        Group {
            title(previewText("\(model.plan.ready.count.formatted()) photos selected.", "Вибрано фото · \(model.plan.ready.count.formatted())"),
                  model.acceptsUnlabelled || model.sendsNameless ? previewText("Photos without names go to the album for private review.", "Фото без імен надійдуть до альбому на приватну перевірку.") :
                  previewText("\(model.plan.unnamed.formatted()) contain unnamed faces detected in the index.", "Фото з обличчями без імен · \(model.plan.unnamed.formatted())"))
            if !model.demo && model.source?.takeout == nil && !model.videoOnly {
                if !model.returning { FamilySearchBox(model: model) }
                DatedLeftOutNote(model: model)
            }
            VStack(spacing: 9) {
                if !model.demo { petProgress; ImportYears(plan: model.plan) }
                total(previewText("Photos scanned", "Перевірено фото"), model.library.shots.count)
                if let issue = model.source?.takeout?.transferIssue(for: model.policy) {
                    note(issue.localizedDescription, warning: true)
                }
                if let t = model.source?.takeout?.totals {
                    total(previewText("In Trash · excluded", "У кошику · пропущено"), t.trashed)
                    total(previewText("Without names", "Без імен"), t.unlabelled)
                    if !model.plainFolder { total(previewText("Unclear Google data", "Неоднозначні дані Google"), t.unreadable) }
                    total(previewText("Selected without a date", "Вибрано без дати"), model.plan.ready.filter { $0.date == nil }.count)
                    total(previewText("Screenshots", "Знімки екрана"), model.library.shots.filter { !$0.hidden && $0.screenshot }.count)
                    if !model.plainFolder { total(previewText("Invalid JSON files", "Пошкоджені файли JSON"), t.invalidJSON) }
                    total(previewText("Unreadable or oversized images", "Нечитабельні або завеликі зображення"), t.skippedFiles)
                    if t.skippedFolders > 0 {
                        total(previewText("Folders skipped · check access and scan again",
                                          "Пропущені папки · перевірте доступ і повторіть пошук"), t.skippedFolders)
                    }
                    let archived = t.archived
                    if model.showArchiveChoice {
                        Toggle(previewText("Include archived Google Photos (\(archived))",
                                           "Додати фото з архіву Google Фото (\(archived))"),
                               isOn: Binding(get: { model.policy.includesArchived },
                                             set: { value in Task { await model.includeArchived(value) } }))
                            .disabled(model.busy || model.exporting || model.scanningPets)
                    }
                    Text(previewText("Trash is excluded. Favorite marks are used for selection on this Mac.",
                                     "Фото з кошика виключено. Позначки улюблених діють для відбору на цьому Mac."))
                        .font(.callout).foregroundStyle(muted)
                }
                total(previewText("Selected by a named pet alone", "Вибрано лише за іменем тварини"), model.plan.pets)
                total(previewText("Blocked by Keep out", "Виключено за правилами"), model.plan[.blocked])
                total(previewText("Too few included people", "Замало вибраних людей"), model.plan[.noMatch])
                if model.plan[.onlyAlone] > 0 {
                    total(previewText("Only one selected member recognised", "Упізнано лише одного вибраного учасника"), model.plan[.onlyAlone])
                    if !model.demo {
                        DisclosureGroup(previewText("Check skipped examples on this Mac", "Переглянути пропущені приклади на цьому Mac"), isExpanded: $model.examplesOpen) {
                            if model.examplesOpen {
                                Text(previewText("If someone was missed, correct the labels in Photos and refresh.",
                                                 "Якщо когось не впізнано, виправте позначки у Фото й оновіть список."))
                                LazyVGrid(columns: [GridItem(.adaptive(minimum: 74))]) {
                                    ForEach(model.plan.alone, id: \.id) {
                                        LocalThumbnail(id: $0.id, since: model.policy.startDate,
                                                       takeout: model.source?.takeout, includingArchived: model.policy.includesArchived)
                                    }
                                }
                            }
                        }.onDisappear { model.examplesOpen = false }
                    }
                }
                total(previewText("Other filters", "Інші фільтри"), model.plan[.skip] + (model.source?.takeout == nil ? model.plan[.hidden] : 0))
                if model.demo {
                    total(previewText("Simulated holds and copies", "Відкладені фото й копії в прикладі"), model.plan[.hold] + model.plan[.known])
                }
            }
            if model.demo {
                note(previewText("Run a simulation with synthetic records. No Photos access, files or uploads.", "Змоделюйте імпорт на вигаданих даних. Без доступу до «Фотографій», запису файлів і надсилання."))
            } else {
                if model.album != nil && !model.plan.ready.isEmpty { comparisonPanel }
                if !model.plan.ready.isEmpty {
                    Text(previewText("A sample of recent matches", "Приклади останніх збігів")).font(.headline)
                    ScrollView(.horizontal) {
                        HStack(spacing: 6) {
                            ForEach(model.plan.ready.prefix(7), id: \.id) {
                                LocalThumbnail(id: $0.id, since: model.policy.startDate,
                                               takeout: model.source?.takeout, includingArchived: model.policy.includesArchived)
                            }
                        }
                    }
                }
                if let album = model.album {
                    note(previewText("Send to \(album.album) at \(model.history.address). Full-size files keep embedded metadata. The album receives locations, dates, source IDs and matched members. Finishing can publish photos to your family.", "Надсилання до \(album.album) за адресою \(model.history.address). Повнорозмірні файли зберігають метадані. Альбом отримує місця, дати, ідентифікатори джерел і знайдених учасників. Після завершення фото можуть стати доступними родині."), warning: true)
                    MemberSummary(model: model)
                        .sheet(isPresented: $model.memberLogin) { MemberApproval(model: model) }
                }
                if model.album == nil {
                    note(previewText("To send photos, go back to Rules and connect your home album. You can also save local copies without a server.", "Щоб надіслати фото, поверніться до правил і під’єднайте домашній альбом. Локальні копії можна зберегти без сервера."))
                }
                note(previewText("Local copies stay in the folder you choose. Use a private, unsynced folder. Files keep metadata and the manifest includes dates, locations, identifiers and included names.", "Копії залишаться у вибраній папці. Виберіть приватну папку без синхронізації. Файли зберігають метадані, а перелік містить дати, місця, ідентифікатори й вибрані імена."), warning: model.album == nil)
            }
        }
    }

    private var result: some View {
        let r = model.report
        return Group {
            title(model.exporting ? previewText("Preparing your selection…", "Підготовка вибраного…") : r.stopped ? previewText("Preparation stopped.", "Підготовку зупинено.") :
                    model.demo ? previewText("Simulation complete.", "Моделювання завершено.") : previewText("Local preparation finished.", "Локальну підготовку завершено."),
                  model.demo ? previewText("No files were created.", "Файлів не створено.") : previewText("No photos were uploaded. Your originals are untouched.", "Фото не надіслано. Оригінали залишилися без змін."))
            ProgressView(value: Double(r.completed), total: Double(max(1, r.completed, model.plan.ready.count)))
            total(model.demo ? previewText("Simulated copies", "Копій у прикладі") : previewText("Files prepared", "Підготовлено файлів"), r.written)
            total(previewText("Unavailable or failed files", "Недоступні файли й помилки"), r.failed)
            if let folder = r.folder {
                Button(previewText("Show folder in Finder", "Показати папку у Finder")) { NSWorkspace.shared.open(folder) }
                note(previewText("Inspect the copies before sharing. Starting another run creates a separate folder.", "Перевірте копії, перш ніж ділитися ними. Для наступного запуску буде створено окрему папку."))
            }
        }
    }

    private var footer: some View {
        HStack {
            if model.stage != .start && !model.exporting {
                Button(previewText("Start over", "Почати спочатку")) { model.reset() }.buttonStyle(.plain)
            }
            Spacer()
            VideoHint(model: model)
            if model.stage != .start && model.stage != .result && model.stage != .people && !(model.returning && model.stage == .preview) && !(model.videoOnly && model.stage == .rules) {
                Button(previewText("Back", "Назад")) { model.stage = Stage.allCases[model.stage.number - 2] }
            }
            switch model.stage {
            case .start where model.showsGreeting: EmptyView()
            case .start:
                Button(previewText("Library check…", "Перевірити медіатеку…")) { Task { await model.connect(checkOnly: true) } }
                Button(previewText("Try the demo", "Спробувати демо")) { model.sample() }
                Button(Locale.preferredLanguages.first?.hasPrefix("uk") == true ? "Використати медіатеку" : "Use this library") { Task { await model.connect() } }
                    .buttonStyle(.borderedProminent)
            case .result:
                if model.exporting {
                    Button(model.sending?.handedOff == true
                           ? previewText("Stop watching", "Припинити стежити") : previewText("Stop", "Зупинити")) { model.stop() }
                } else if model.sendStopped && !model.history.processingOnAlbum {
                    if model.source != nil { Button(previewText("Back to the preview", "Назад до перегляду")) { model.backToPreview() } }
                    if model.readAgain {
                        Button(previewText("Read Photos again", "Прочитати Фото ще раз")) { Task { await model.readPhotosAgain() } }.buttonStyle(.borderedProminent)
                    } else { Button(previewText("Resume", "Продовжити")) { model.send() }.buttonStyle(.borderedProminent) }
                }
            case .preview where model.nothingNew: EmptyView()
            case .preview:
                if model.album != nil {
                    Button(!model.history.unfinished ? (model.videos == nil ? previewText("Send to album", "Надіслати до альбому") : previewText("Start", "Почати")) : previewText("Resume import", "Продовжити імпорт")) { model.confirmSend() }
                        .buttonStyle(.borderedProminent)
                        .disabled(model.history.processingOnAlbum || model.comparing || !model.allowed || model.memberProblem != nil || !model.hasTransfer || model.checksVideos)
                }
                if !model.videoOnly && !model.returning {
                    Button(model.demo ? previewText("Run simulation", "Змоделювати") : previewText("Local copies…", "Локальні копії…")) { model.startExport() }
                        .disabled(model.plan.ready.isEmpty || !model.allowed)
                }
            default:
                Button(model.stage == .rules ? previewText("Preview", "Попередній перегляд") : previewText("Continue", "Далі")) {
                    if model.choosingMedia { Task { await model.chooseMedia() }; return }
                    if model.stage == .rules { Task { await model.preview() }; return }
                    if model.returning { Task { await model.continueFromPeople() } } else { model.leavePeople() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(!model.canAdvance)
            }
        }.controlSize(.large)
    }
}

private struct PersonRow: View {
    let person: Person
    let count: Int
    var skippedOnly = false
    let ambiguous: Bool
    @Binding var role: Rule

    var body: some View {
        HStack {
            Text(person.pet ? "🐾" : String(person.name.prefix(1))).font(.title3.bold())
                .frame(width: 34, height: 34).background(pine.opacity(0.1), in: Circle())
            VStack(alignment: .leading) {
                Text(person.name).bold().lineLimit(1)
                Text(skippedOnly ? previewText("Skipped files only", "Лише пропущені файли") :
                     ambiguous ? previewText("\(count.formatted()) photos · card …\(person.id.suffix(5))", "\(count.formatted()) фото · картка …\(person.id.suffix(5))") : previewText("\(count.formatted()) photos", "\(count.formatted()) фото"))
                    .font(.caption).foregroundStyle(muted)
            }
            Spacer()
            HStack(spacing: 2) {
                ForEach(Rule.allCases.filter { !person.pet || $0 != .withOthers }, id: \.self) { option in
                    let label = option.label
                    let selected = option == role
                    let color = option == .exclude ? rust : (option.selected ? pine : Color(nsColor: .controlBackgroundColor))
                    Button { role = option } label: {
                        Text(person.unnamed && option == .neutral ? previewText("Nobody we need", "Ніхто з наших") : label).font(.callout.weight(.medium))
                            .frame(width: person.unnamed && option == .neutral ? 125 : (option == .withOthers ? 112 : 80), height: 30)
                            .foregroundStyle(selected && option != .neutral ? paper : ink)
                            .background(selected ? color : .clear, in: RoundedRectangle(cornerRadius: 7))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("\(person.name), \(label)")
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }.padding(3).background(.black.opacity(0.05), in: RoundedRectangle(cornerRadius: 9))
        }.padding(.vertical, 8)
    }
}

private final class Thumbnail: ObservableObject {
    @Published var image: NSImage?
}

struct LocalThumbnail: View {
    let id: String
    var region: PeopleIndex.Region?
    let since: Date?
    var takeout: TakeoutLibrary?
    var includingArchived = false
    var side: CGFloat = 72, cloud = false
    var initials: String?
    @StateObject private var thumbnail = Thumbnail()
    /// For pictures of the window with invented photos.
    @MainActor static var drawn: ((String) -> NSImage?)?
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8).fill(pine.opacity(0.1))
            if let image = thumbnail.image ?? Self.drawn?(id) { Image(nsImage: image).resizable().scaledToFill() }
            else if let initials { Text(initials).fontWeight(.medium) }
            else { Image(systemName: "photo").foregroundStyle(.secondary) }
        }
        .frame(width: side, height: side).clipShape(RoundedRectangle(cornerRadius: 8))
        .onAppear {
            if let takeout {
                Task {
                    let picture = await Task.detached { try? takeout.thumbnail(id, size: Int(side * 2) + 16, includingArchived: includingArchived) }.value
                    if let picture { thumbnail.image = NSImage(cgImage: picture, size: .zero) }
                }
                return
            }
            guard let asset = SourceLibrary.visibleAsset(id) else { return }
            if let since, asset.creationDate.map({ $0 >= since }) != true { return }
            let options = PHImageRequestOptions()
            options.isNetworkAccessAllowed = cloud
            let size: CGFloat = region == nil ? side * 2 + 16 : 960
            PHImageManager.default().requestImage(for: asset, targetSize: CGSize(width: size, height: size),
                                                  contentMode: region == nil ? .aspectFill : .aspectFit, options: options) { item, _ in
                guard let item else { return }
                DispatchQueue.main.async {
                    guard let region else { thumbnail.image = item; return }
                    guard let cg = item.cgImage(forProposedRect: nil, context: nil, hints: nil),
                          let face = cg.cropping(to: region.crop(width: cg.width, height: cg.height)) else { return }
                    thumbnail.image = NSImage(cgImage: face, size: .zero)
                }
            }
        }
    }
}
