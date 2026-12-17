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

private let ink = Color(red: 0.09, green: 0.23, blue: 0.21)
private let pine = Color(red: 0.035, green: 0.39, blue: 0.31)
private let muted = Color(red: 0.28, green: 0.37, blue: 0.35)
private let rust = Color(red: 0.68, green: 0.25, blue: 0.11)
private let paper = Color(red: 0.995, green: 0.99, blue: 0.965)

struct WizardView: View {
    @ObservedObject var model: Wizard

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            VStack(alignment: .leading, spacing: 18) {
                HStack {
                    Text(model.stage == .result ? (model.sending == nil ? "LOCAL PREPARATION" : "ALBUM IMPORT") : "STEP \(model.stage.number) OF 5")
                        .tracking(1.7).font(.caption.bold()).foregroundStyle(rust)
                    Spacer()
                    if model.stage != .start {
                        Label(model.demo ? "Demo · fictional library" : model.source?.takeout == nil ? "Apple Photos · this Mac" : model.plainFolder ? previewText("Local folder", "Локальна папка") : "Google Photos Takeout",
                              systemImage: model.demo ? "sparkles" : "photo.on.rectangle")
                            .foregroundStyle(muted)
                    }
                }
                if !model.busy && !model.exporting && model.history.unfinished {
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
                if model.busy {
                    Spacer()
                    if !model.readingExport.isEmpty {
                        ProgressView(model.readingExport)
                        Button(previewText("Stop", "Зупинити")) { model.exportTask?.cancel() }
                    } else { ProgressView("Reading the local People index…").frame(maxWidth: .infinity) }
                    Spacer()
                } else {
                    if (model.stage == .people || model.stage == .preview), model.library.pendingIndexCount > 0 {
                        let count = model.library.pendingIndexCount
                        note(previewText(
                            count == 1 ? "1 photo is still being prepared by Photos. Try again later."
                                : "\(count) photos are still being prepared by Photos. Try again later.",
                            "Програма «Фотографії» ще обробляє \(count) фото. Спробуйте пізніше."))
                    }
                    switch model.stage {
                    case .start: ScrollView { VStack(alignment: .leading, spacing: 18) { start } }
                    case .people:
                        if model.issues.isEmpty && (model.plainFolder || (model.source?.takeout != nil && model.library.people.isEmpty)) {
                            ScrollView { VStack(alignment: .leading, spacing: 16) { folderSelection } }
                        } else if model.issues.isEmpty { people }
                        else { CardRepairView(model: model) }
                    case .privacy: ScrollView { VStack(alignment: .leading, spacing: 16) { privacy } }
                    case .rules: ScrollView { VStack(alignment: .leading, spacing: 16) { rules } }
                    case .preview: ScrollView { VStack(alignment: .leading, spacing: 16) { preview } }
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
        .background(paper).tint(pine).environment(\.colorScheme, .light).preferredColorScheme(.light)
        .sheet(isPresented: Binding(get: { model.check != nil }, set: { if !$0 { model.check = nil } })) {
            if let report = model.check {
                VStack(alignment: .leading, spacing: 15) {
                    Text("Library check").font(.title2.bold())
                    Text(report.failedCheck == 0 ? "Counts only. A value of −1 means unavailable." :
                         "Check failed at " + ["", "read-only open", "face keys", "assets", "cards", "groups", "Photos access", "local availability"][report.failedCheck])
                    ScrollView {
                        Text(String(decoding: report.json, as: UTF8.self))
                            .font(.system(.body, design: .monospaced)).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    if let progress = model.availabilityProgress {
                        HStack {
                            ProgressView().controlSize(.small)
                            Text(progress)
                            Button("Stop") { model.probe?.cancel() }
                        }
                    } else if report.failedCheck == 0 && report.checkedStills < 0 {
                        Text("Optional check reads each visible still locally. It may take a long time. No downloads or exports.").font(.callout)
                        Button("Check which photos need iCloud") {
                            Task { await model.measureAvailability() }
                        }
                    }
                    HStack {
                        Button("Close") { model.check = nil }
                        Spacer()
                        Button("Save numbers…") {
                            let panel = NSSavePanel()
                            panel.nameFieldStringValue = "OurDays-Check.json"
                            if panel.runModal() == .OK, let url = panel.url {
                                do { try report.json.write(to: url, options: .atomic) }
                                catch { model.check = nil; model.message = "Could not save the report." }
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
            ForEach(Stage.allCases.dropLast(), id: \.self) { item in
                let current = item == model.stage
                let complete = item.number < model.stage.number
                HStack(spacing: 12) {
                    Image(systemName: complete ? "checkmark.circle.fill" : "\(item.number).circle")
                        .font(.title2)
                    Text(item.rawValue).fontWeight(current ? .semibold : .regular)
                }
                .foregroundStyle(.white.opacity(current ? 1 : 0.76))
                .padding(11).frame(maxWidth: .infinity, alignment: .leading)
                .background(.white.opacity(current ? 0.13 : 0), in: RoundedRectangle(cornerRadius: 11))
            }
            Spacer()
            Image(systemName: "lock.shield").font(.title2)
            Text("Local by design").fontWeight(.semibold)
            Text("Rules and import history stay on this Mac. Preview saves your choices.")
                .font(.callout).foregroundStyle(.white.opacity(0.8)).fixedSize(horizontal: false, vertical: true)
        }
        .padding(24).frame(width: 222).frame(maxHeight: .infinity)
        .foregroundStyle(.white).background(ink)
    }

    private func title(_ text: String, _ detail: String) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            Text(text).font(.system(size: 32, weight: .medium, design: .serif)).foregroundStyle(ink)
            Text(detail).foregroundStyle(muted).fixedSize(horizontal: false, vertical: true)
        }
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
            title("Choose which photos to share.",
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
            Label("Try the demo to practice without library access.", systemImage: "sparkles")
            Label("For a first import, choose a short date range in Rules.", systemImage: "calendar")
            Label("Connect your home album in Rules, or save private copies on this Mac.", systemImage: "folder")
            note("The Apple Photos reader is experimental. Library check tests whether your People cards can be read on this Mac.")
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
        Toggle(previewText("Include photos without names", "Додати фото без імен"), isOn: Binding(
            get: { model.policy.includeUnlabelled == true },
            set: { model.policy.includeUnlabelled = $0; if $0 { model.policy.minimum = 1 } }
        ))
        Text(previewText("The album checks these photos privately. A confirmed name or a verified automatic match can add them to the family album. The rest wait in Sort imports.",
                         "Альбом перевірить ці фото приватно. Підтверджене ім’я або перевірений автоматичний збіг дозволить додати їх до родинного альбому. Решта чекатимуть у розділі сортування."))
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
    }

    private var people: some View {
        Group {
            title("Who should be in the album?",
                  previewText("Only together requires another selected person or an allowed pet. Keep out always skips the whole photo.",
                              "«Лише разом» потребує ще однієї вибраної людини або дозволеної тварини. Keep out завжди виключає весь знімок."))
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
                TextField("Find a person", text: $model.query).textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 260)
                Spacer()
                if model.demo { Button("Select sample family") { model.selectExamples() } }
                Button("Refresh") { Task { await model.refresh() } }
            }
            if model.participantCount < model.policy.minimum && model.policy.minimum > 1 {
                note(cardText("Choose another person or change the minimum in Rules.",
                              "Виберіть ще одну людину або змініть мінімум у правилах."), warning: true)
            }
            if model.plan.paused {
                note("A saved card could not be verified. Refresh or start over before continuing.", warning: true)
            } else if model.refreshed {
                Text("List refreshed. Check new names and choose Keep out where needed.").foregroundStyle(pine)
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
                            Button(model.groupsShown == 0 ? "Review largest unnamed groups" : "Hide unnamed groups") {
                                model.groupsShown = model.groupsShown == 0 ? 20 : 0
                            }.padding(.vertical, 8)
                            if model.groupsShown > 0 {
                                Text("Choose Include to match a group to an album member. Nobody we need leaves other matches unchanged. Crops stay on screen.").foregroundStyle(muted)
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
                                    Button("Show 20 more") { model.groupsShown += 20 }
                                }
                            }
                        }
                    }
                    if model.shown.isEmpty && model.library.people.isEmpty { Text("No matches. Check the name in Photos.").padding() }
                }
            }
            HStack {
                Text("\(model.policy.included.count) included").foregroundStyle(pine)
                Text("·  \(model.policy.blocked.count) kept out").foregroundStyle(rust)
                Spacer()
                Text("\(model.plan.ready.count) matching photos").bold()
            }.monospacedDigit()
        }
    }

    private var privacy: some View {
        Group {
            if model.plainFolder {
                title(previewText("Check the folder before sending", "Перевірте папку перед надсиланням"),
                      previewText("All subfolders are included. People exclusions from other libraries do not apply. Move anything you want to keep out to a different folder before continuing.",
                                  "Вкладені папки також включено. Виключення людей з інших медіатек не діють. Заздалегідь відкладіть приватні файли в іншу папку."))
                Toggle(previewText("I checked this folder and its subfolders", "Я перевірив папку й вкладені папки"),
                       isOn: Binding(get: { model.needsNaming == false }, set: { model.needsNaming = $0 ? false : nil }))
            } else {
            title("Anyone else to keep out?",
                  model.source?.takeout == nil ? "Is someone you want to exclude still unnamed in Photos?" :
                  previewText("Does this export miss anyone you want to exclude?", "В експорті немає когось, кого слід виключити?"))
            Picker("Unnamed people", selection: $model.needsNaming) {
                Text("No, continue with my choices").tag(Optional(false))
                Text("Yes, I need to name someone first").tag(Optional(true))
            }.pickerStyle(.radioGroup).labelsHidden()
            if model.needsNaming == true {
                note(model.source?.takeout != nil ? previewText("Name them in Google Photos and make a fresh export. Start over to choose it.",
                    "Назвіть їх у Google Фото й створіть новий експорт. Почніть спочатку, щоб вибрати його.") :
                     model.demo ? "Try a refresh to add Taylor to the sample People list. Choose Keep out for the new card and continue." :
                     "In Photos, open a picture of that person. Choose View → Show Face Names. Name the face and check the matches in People & Pets. Then refresh and mark the new card Keep out.")
                Button(model.demo ? "Simulate refresh with Taylor" : "Refresh and check People") {
                    Task { await model.refresh() }
                }
            }
            note(previewText("Missing or incorrect labels can let someone through. Check the cards before proceeding.",
                             "Якщо мітка відсутня або неправильна, людина може потрапити в альбом. Перевірте картки."), warning: true)
            Text("These rules apply only to this library. A second contributor may have a separate copy.")
                .foregroundStyle(muted)
            }
        }
    }

    private var rules: some View {
        Group {
            title("Choose your rules.", "Apply these settings to this run. Hidden photos stay out.")
            if model.policy.minimum > model.participantCount && model.policy.minimum > 1 {
                note(cardText("You chose at least two people. Choose At least one here or go back to include another person.",
                              "Ви вибрали щонайменше двох людей. Виберіть «Принаймні одна» або поверніться й додайте ще одну людину."), warning: true)
            }
            if model.policy.includeUnlabelled != true {
            Picker("Included people per photo", selection: $model.policy.minimum) {
                Text(cardText("At least one", "Принаймні одна")).tag(1)
                Text(cardText("At least two", "Принаймні дві")).tag(2).disabled(model.participantCount < 2)
            }.fixedSize()
            }
            if !model.demo {
                ImportDates(model: model)
            }
            if model.policy.minimum > 1 {
                Text(previewText("At least two already applies Only together to everyone.",
                                 "Правило «Принаймні дві» вже застосовує «Лише разом» до всіх."))
                    .font(.callout).foregroundStyle(muted)
            }
            Toggle(model.source?.takeout == nil ? "Skip screenshots" :
                   previewText("Skip screenshots by filename", "Пропускати знімки екрана за назвою файлу"),
                   isOn: .constant(true)).disabled(true)
            if !model.demo && !model.plainFolder { petOption }
            if !model.plainFolder { Toggle("Only include favorites", isOn: $model.policy.favoritesOnly) }
            if !model.demo && model.source?.takeout == nil {
                Toggle(previewText("Allow iCloud downloads for the optional search, local copies and sending",
                                   "Дозволити завантаження з iCloud для додаткового пошуку, локальних копій і надсилання"), isOn: $model.download)
                Text("If off, any unavailable images are skipped and counted.").foregroundStyle(muted)
            }
            if !model.demo { Divider(); AlbumConnection(model: model) }
            if model.acceptsUnlabelled, let album = model.album, album.unlabelledImport == true, album.faceReader != true {
                note(previewText("Automatic face checks are unavailable. Photos without names will wait for you in Sort imports.",
                                 "Автоматична перевірка облич недоступна. Фото без імен чекатимуть на вас у розділі сортування."), warning: true)
            }
            note(model.demo ? "The demo simulates private review and duplicate detection. No images will be written." :
                 "This Mac does not screen documents or sensitive content. Review your selection before sharing.", warning: !model.demo)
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
                    .disabled(!model.mapped || !model.allowed || model.needsNaming != false)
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
            title("\(model.plan.ready.count.formatted()) photos selected.",
                  model.acceptsUnlabelled ? previewText("Photos without names go to the album for private review.", "Фото без імен надійдуть до альбому на приватну перевірку.") :
                  "\(model.plan.unnamed.formatted()) contain unnamed faces detected in the index.")
            VStack(spacing: 9) {
                if !model.demo { petProgress; ImportYears(plan: model.plan) }
                total("Photos scanned", model.library.shots.count)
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
                total("Blocked by Keep out", model.plan[.blocked])
                total("Too few included people", model.plan[.noMatch])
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
                total("Other filters", model.plan[.skip] + (model.source?.takeout == nil ? model.plan[.hidden] : 0))
                if model.demo {
                    total("Simulated holds and copies", model.plan[.hold] + model.plan[.known])
                }
            }
            if model.demo {
                note("Run a simulation with synthetic records. No Photos access, files or uploads.")
            } else {
                if model.album != nil && !model.plan.ready.isEmpty { comparisonPanel }
                if !model.plan.ready.isEmpty {
                    Text("A sample of recent matches").font(.headline)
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
                    note("Send to \(album.album) at \(model.history.address). Full-size files keep embedded metadata. The album receives locations, dates, source IDs and matched members. Finishing can publish photos to your family.", warning: true)
                    MemberSummary(model: model)
                        .sheet(isPresented: $model.memberLogin) { MemberApproval(model: model) }
                }
                if model.album == nil {
                    note("To send photos, go back to Rules and connect your home album. You can also save local copies without a server.")
                }
                note("Local copies stay in the folder you choose. Use a private, unsynced folder. Files keep metadata and the manifest includes dates, locations, identifiers and included names.", warning: model.album == nil)
            }
        }
    }

    private var result: some View {
        let r = model.report
        return Group {
            title(model.exporting ? "Preparing your selection…" : r.stopped ? "Preparation stopped." :
                    model.demo ? "Simulation complete." : "Local preparation finished.",
                  model.demo ? "No files were created." : "No photos were uploaded. Your originals are untouched.")
            ProgressView(value: Double(r.completed), total: Double(max(1, r.completed, model.plan.ready.count)))
            total(model.demo ? "Simulated copies" : "Files prepared", r.written)
            total("Unavailable or failed files", r.failed)
            if let folder = r.folder {
                Button("Show folder in Finder") { NSWorkspace.shared.open(folder) }
                note("Inspect the copies before sharing. Starting another run creates a separate folder.")
            }
        }
    }

    private var footer: some View {
        HStack {
            if model.stage != .start && !model.exporting {
                Button("Start over") { model.reset() }.buttonStyle(.plain)
            }
            Spacer()
            if model.stage != .start && model.stage != .result && model.stage != .people {
                Button("Back") { model.stage = Stage.allCases[model.stage.number - 2] }
            }
            switch model.stage {
            case .start:
                Button("Library check…") { Task { await model.connect(checkOnly: true) } }
                Button("Try the demo") { model.sample() }
                Button(Locale.preferredLanguages.first?.hasPrefix("uk") == true ? "Використати медіатеку" : "Use this library") { Task { await model.connect() } }
                    .buttonStyle(.borderedProminent)
            case .result:
                if model.exporting {
                    Button(model.sending?.handedOff == true
                           ? previewText("Stop watching", "Припинити стежити") : previewText("Stop", "Зупинити")) { model.stop() }
                } else if model.sendStopped && !model.history.processingOnAlbum {
                    Button("Resume") { model.send() }.buttonStyle(.borderedProminent)
                }
            case .preview:
                if model.album != nil {
                    Button(!model.history.unfinished ? "Send to album" : "Resume import") { model.confirmSend() }
                        .buttonStyle(.borderedProminent)
                        .disabled(model.history.processingOnAlbum || model.comparing || !model.allowed || model.memberProblem != nil || model.toSend.isEmpty)
                }
                Button(model.demo ? "Run simulation" : "Local copies…") { model.startExport() }
                    .disabled(model.plan.ready.isEmpty || !model.allowed)
            default:
                Button(model.stage == .rules ? previewText("Preview", "Попередній перегляд") : "Continue") {
                    if model.stage == .rules { Task { await model.preview() }; return }
                    model.stage = Stage.allCases[model.stage.number]
                }
                .buttonStyle(.borderedProminent)
                .disabled(!model.canAdvance || (model.stage == .privacy && model.needsNaming != false))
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
                     ambiguous ? "\(count.formatted()) photos · card …\(person.id.suffix(5))" : "\(count.formatted()) photos")
                    .font(.caption).foregroundStyle(muted)
            }
            Spacer()
            HStack(spacing: 2) {
                ForEach(Rule.allCases.filter { !person.pet || $0 != .withOthers }, id: \.self) { option in
                    let label = option == .withOthers ? previewText("Only together", "Лише разом") : option.rawValue
                    let selected = option == role
                    let color = option == .exclude ? rust : (option.selected ? pine : Color.white)
                    Button { role = option } label: {
                        Text(person.unnamed && option == .neutral ? "Nobody we need" : label).font(.callout.weight(.medium))
                            .frame(width: person.unnamed && option == .neutral ? 125 : (option == .withOthers ? 112 : 80), height: 30)
                            .foregroundStyle(selected && option != .neutral ? .white : ink)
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
    @StateObject private var thumbnail = Thumbnail()
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8).fill(pine.opacity(0.1))
            if let image = thumbnail.image { Image(nsImage: image).resizable().scaledToFill() }
            else { Image(systemName: "photo").foregroundStyle(.secondary) }
        }
        .frame(width: 72, height: 72).clipShape(RoundedRectangle(cornerRadius: 8))
        .onAppear {
            if let takeout {
                Task {
                    let picture = await Task.detached { try? takeout.thumbnail(id, size: 160, includingArchived: includingArchived) }.value
                    if let picture { thumbnail.image = NSImage(cgImage: picture, size: .zero) }
                }
                return
            }
            guard let asset = SourceLibrary.visibleAsset(id) else { return }
            if let since, asset.creationDate.map({ $0 >= since }) != true { return }
            let options = PHImageRequestOptions()
            options.isNetworkAccessAllowed = false
            let size: CGFloat = region == nil ? 160 : 960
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
