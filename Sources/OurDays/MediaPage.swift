import AlbumCore
import SwiftUI

extension Wizard {
    // These tasks can inspect the same photo. Report one active operation at a
    // time instead of adding candidate counts to the selected photo count.
    var showMediaCheck: Bool {
        guidedCheck && stage == .preview && !exporting &&
            (checksVideos || scanningPets || checkingFamily)
    }

    var checkingFamily: Bool { search?.state == .checking || search?.isRunning == true }

    var canReviewNow: Bool { showMediaCheck && checkingFamily && !checksVideos && !scanningPets }

    func reviewSelectionNow() {
        guard canReviewNow else { return }
        // Staying in .preview preserves the live search and its pending answers.
        guidedCheck = false
    }

    var checkProgress: VideoCheck? {
        if checksVideos { return videoCheck }
        if search?.isRunning == true, let progress = search?.progress {
            return VideoCheck(done: progress.done, all: progress.all)
        }
        return nil
    }

    func checkSelection() async {
        guard stage == .rules, canAdvance, reviewed, !connecting, !busy, !history.unfinished else { return }
        guidedCheck = true
        await preview()
        if !showMediaCheck { guidedCheck = false }
    }

    func stopSelectionCheck() {
        guard showMediaCheck else { return }
        stage = .rules
    }
}

struct MediaPage: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                ImportStatus(model: model, step: model.showMediaCheck ? 5 : 4)
                Spacer()
                Menu {
                    Button(entry.large ? previewText("Standard text", "Звичайний текст") : previewText("Larger text", "Більший текст")) { entry.large.toggle() }
                    if !model.showMediaCheck {
                        Button(previewText("Use previous layout", "Попередній вигляд")) { entry.advanced = true }
                    }
                } label: { Image(systemName: "ellipsis.circle") }
                .menuStyle(.borderlessButton).fixedSize().accessibilityLabel(previewText("Import options", "Параметри імпорту"))
            }.frame(maxWidth: 704).padding(.horizontal, 24).padding(.top, 24)
            ScrollViewReader { page in
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        if model.showMediaCheck { checking } else { selection }
                    }.frame(maxWidth: 704, alignment: .leading).padding(24).frame(maxWidth: .infinity)
                }
                .onChange(of: model.videoPlace) { _, place in
                    guard let place else { return }
                    page.scrollTo(place, anchor: .center)
                    model.videoPlace = nil
                }

            }
            Divider()
            HStack {
                if model.showMediaCheck {
                    Button(previewText("Stop", "Зупинити")) { model.stopSelectionCheck() }.keyboardShortcut(.cancelAction)
                    Spacer()
                    if model.canReviewNow {
                        Button(previewText("Review selection now", "Переглянути вибір зараз")) { model.reviewSelectionNow() }
                            .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    } else if !model.checkingFamily {
                        Text(previewText("Stopping keeps your choices.", "Після зупинки ваш вибір збережеться.")).foregroundStyle(.secondary)
                    }
                } else {
                    Button(previewText("Back", "Назад")) {
                        if model.videoOnly { entry.page = .code } else { model.stage = .people }
                    }.keyboardShortcut(.cancelAction)
                    Spacer()
                    if model.videoHint != nil { VideoHint(model: model) }
                    else if !model.canAdvance {
                        Text(previewText("Check the number of people in People and rules.", "Перевірте кількість людей у розділі «Люди й правила»."))
                    }
                    Button(previewText("Check selection", "Перевірити вибір")) {
                        Task { await model.checkSelection() }
                    }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(!model.canAdvance)
                }
            }.controlSize(.large).frame(maxWidth: 704).padding(.horizontal, 24).padding(.vertical, 16)
        }
        .font(.system(size: entry.large ? 19 : 14))
        .frame(minWidth: 720, minHeight: 520).background(Color(nsColor: .windowBackgroundColor))
        .disabled(model.connecting)
        .alert("Our Days", isPresented: Binding(get: { model.message != nil }, set: { if !$0 { model.message = nil } })) {
            Button("OK") { model.message = nil }
        } message: { Text(model.message ?? "") }
    }

    @ViewBuilder private var selection: some View {
        Text(previewText("Choose what to check", "Що перевірити")).importTitle(entry.large)
        Text(model.maySearchDuringCheck
             ? previewText("You review the selection before sending the originals.", "Перед надсиланням оригіналів ви переглянете вибір.")
             : previewText("Nothing is sent yet. You review the selection first.", "Поки що нічого не надіслано. Спершу ви переглянете вибір."))
        Text(model.plainFolder ? previewText("Photo folder", "Папка з фото") : model.source?.takeout == nil ? "Apple Photos" : "Google Photos Takeout").bold()
        VStack(alignment: .leading, spacing: 14) {
            if model.mediaImport {
                MediaPicker(model: model)
                Divider()
            }
            DisclosureGroup {
                ImportDates(model: model).padding(.vertical, 8)
            } label: {
                Label(model.chosenDays.isEmpty ? previewText("All years", "Усі роки") : previewText("Dates", "Дати") + model.chosenDays, systemImage: "calendar")
            }
            if !model.videoOnly {
                Divider()
                DisclosureGroup {
                    VStack(alignment: .leading, spacing: 12) {
                        ClassicWizardView(model: model, guided: true).rules(compact: true)
                    }.padding(.vertical, 10)
                } label: {
                    Label(previewText("People and rules", "Люди й правила"), systemImage: "person.2")
                    Spacer()
                    Text(previewText("Included · \(model.participantCount)   Kept out · \(model.policy.blocked.count)",
                                     "Додано · \(model.participantCount)   Виключено · \(model.policy.blocked.count)")).foregroundStyle(.secondary)
                }
            }
        }.padding(18).importCard()
        if model.wantsVideos {
            Text(previewText("Photo rules don’t filter videos. Our Days doesn’t send Apple Photos names with videos.",
                             "Правила для фото не фільтрують відео. Our Days не надсилає імена з Фото Apple разом із відео."))
        }
        if model.mediaImport { VideoRules(compact: true, model: model) }
        if model.maySearchDuringCheck {
            Text(previewText("Your saved family search can send small copies of unnamed photos to the album during this check.",
                             "Під час перевірки збережений пошук родини може надіслати до альбому малі копії фото без імен."))
        }
        if !model.videoOnly {
            Text(previewText("Hidden photos stay out. Review private items yourself before sharing.", "Приховані фото пропускаються. Перед надсиланням перевірте приватні матеріали.")).foregroundStyle(.secondary)
        }
        AlbumConnection(model: model)
    }

    @ViewBuilder private var checking: some View {
        let title = model.videoOnly ? previewText("Checking videos", "Перевіряємо відео") :
            model.wantsVideos && model.videoEnabled ? previewText("Checking photos and videos", "Перевіряємо фото й відео") :
            previewText("Checking photos", "Перевіряємо фото")
        Text(title).importTitle(entry.large)
        VStack(alignment: .leading, spacing: 14) {
            let status = model.checksVideos ? previewText("Checking video sizes and availability", "Перевіряємо розміри й доступність відео") :
                model.search?.state == .waiting ? previewText("Waiting for the album", "Очікуємо на альбом") :
                model.search?.isRunning == true || model.search?.state == .checking ? previewText("Checking photos without names", "Перевіряємо фото без імен") : model.petStatus
            Text(status).bold()
            if let progress = model.checkProgress, progress.all > 0 {
                let done = min(progress.done, progress.all)
                ProgressView(value: Double(done), total: Double(progress.all)).accessibilityLabel(status)
                Text(previewText("\(done.formatted()) of \(progress.all.formatted())", "\(done.formatted()) з \(progress.all.formatted())")).monospacedDigit()
            } else {
                ProgressView().progressViewStyle(.linear).accessibilityLabel(status)
            }
            Divider()
            Text(previewText("Large files and items in the cloud can take several minutes.", "Великі файли й матеріали в хмарі можуть потребувати кількох хвилин."))
        }.padding(18).importCard()
        if model.checkingFamily {
            if model.canReviewNow {
                Text(previewText("The search continues while you review.", "Пошук триватиме під час перегляду."))
            }
            Text(previewText("Stop keeps your choices and the album’s saved answers. The next check continues from there.",
                             "Після зупинки ваш вибір і збережені відповіді альбому залишаться. Наступна перевірка продовжиться з цього місця."))
                .foregroundStyle(.secondary)
        }
    }
}
