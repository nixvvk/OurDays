import AlbumCore
import SwiftUI
import UserNotifications

extension Wizard {
    func requestFinishAlert() {
        let run = sendID
        Task {
            let allowed = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert])) == true
            guard sendID == run, exporting else { return }
            notifyOnFinish = allowed
            if !allowed {
                message = previewText("Allow notifications for Our Days in System Settings or check the result here.",
                                      "Дозвольте сповіщення для Our Days у системних параметрах або перевірте результат тут.")
            }
        }
    }

    private func finishedAlert(_ result: TransferProgress) {
        guard result.handedOff, !NSApp.isActive else { return }
        NSApp.requestUserAttention(.informationalRequest)
        guard notifyOnFinish else { return }
        // Never put names, counts, destinations or private links on the lock screen.
        let content = UNMutableNotificationContent()
        content.title = result.trackingProcessing
            ? previewText("Photo processing complete", "Обробку фото завершено")
            : previewText("Import complete", "Імпорт завершено")
        content.body = previewText("Open Our Days to see the results.", "Відкрийте Our Days, щоб переглянути результат.")
        let request = UNNotificationRequest(identifier: sendID.uuidString, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request) { _ in }
    }

    func checkLastImport(_ file: HistoryFile) {
        guard !busy, !exporting, !comparing, !connecting, let saved = try? file.load(), saved.processingOnAlbum else { return }
        store = file
        history = saved
        let run = UUID()
        sendID = run
        notifyOnFinish = false
        stage = .result
        exporting = true
        sendStopped = false
        uploadEstimate = UploadEstimate()
        sendingClips = (saved.policy.media ?? .photos) != .photos
        var waiting = TransferProgress()
        waiting.handedOff = true
        waiting.phase = previewText("Checking import progress…", "Перевіряємо стан імпорту…")
        sending = waiting
        let update = progressUpdate(run), keys = keys
        let work = Task.detached(priority: .utility) {
            let client = try await AlbumClient.saved(saved, keys: keys)
            let current = try await client.info()
            guard current.backgroundImport == true, saved.matches(current) else { throw TransferError.changed }
            var watcher = Transfer(client: client, store: file, history: saved,
                                   read: { _ in throw TransferError.changed }, update: update)
            return try await watcher.follow(includeProcessing: current.processingProgress == true)
        }
        observe(work, store: file, reviewed: saved)
    }

    func confirmSetAside() {
        guard !exporting, !comparing, !connecting, !busy, history.unfinished, let store else { return }
        let expected = history
        let question = NSAlert()
        question.messageText = previewText("Set aside this unfinished import?", "Відкласти незавершений імпорт?")
        question.informativeText = previewText(
            "This Mac will forget the unfinished batch and keep earlier import history. Batches already handed to the server will still finish. This action sends and deletes no photos. You can review your selection and start again.",
            "Цей Mac забуде незавершену партію та збереже історію імпорту. Сервер завершить обробку вже переданих партій. Ця дія не надсилає й не видаляє фото. Ви зможете переглянути вибір і почати знову.")
        question.addButton(withTitle: previewText("Go back", "Назад")).keyEquivalent = "\r"
        question.addButton(withTitle: previewText("Set aside", "Відкласти"))
        guard question.runModal() == .alertSecondButtonReturn else { return }
        do {
            history = try store.setAside(expected)
            clearComparison()
            if stage == .result && source == nil {
                reset()
            } else if stage == .result {
                sending = nil
                sendStopped = false
                reviewed = false
                library = history.applying(to: library)
                stage = .people
            }
        } catch { message = error.localizedDescription }
    }

    func confirmSend() {
        let count = uncheckedFiles
        guard count > 0 else { beginApprovedSend(unchecked: false); return }
        let question = NSAlert()
        question.messageText = previewText("Send without finishing the exact check?",
                                           "Надіслати без повної перевірки збігів?")
        question.informativeText = previewText(
            "Files without an exact check: \(count). These could upload again. Go back to check for changes, or continue. Matches and disputes from this check stay out.",
            "Файлів без точної перевірки: \(count). Можливе повторне надсилання. Поверніться й перевірте зміни або продовжте. Збіги й спірні файли з цієї перевірки не надсилатимуться.")
        question.addButton(withTitle: previewText("Go back", "Назад")).keyEquivalent = "\r"
        question.addButton(withTitle: previewText("Send without checking", "Надіслати без перевірки"))
        if question.runModal() == .alertSecondButtonReturn { beginApprovedSend(unchecked: true) }
    }

    func send(allowUnchecked: Bool = false) {
        guard !busy, !exporting, allowed, mapped, reviewed, let source, let store,
              let album, hasTransfer, history.address == address else { return }
        guard !comparing, !checksVideos, allowUnchecked || uncheckedFiles == 0 else { return }
        guard policy == history.policy else { message = TransferError.changed.localizedDescription; return }
        let missed: [Shot], looks = store.looks
        do { missed = try takeFound() } catch { message = error.localizedDescription; return }
        let approved = plan.ready, transferSelection = videoOnly ? [] : toSend
        let clips = videoEnabled ? reviewedClips : []
        let people = library.people, settings = policy, network = download
        let videoFiles = fileVideos, input = fileSource
        do {
            history = try store.begin(importRun, expected: history)
            if source.takeout != nil && !transferSelection.isEmpty {
                history = try store.beginTakeout(transferSelection, expected: history, album: album)
            }
        } catch { message = error.localizedDescription; return }
        let reviewed = history
        // The search looked at small copies from iCloud, so the photos that it found may come from there too.
        let cloud = reviewed.search?.cloud == true
        let run = UUID()
        sendID = run
        notifyOnFinish = false
        uploadEstimate = UploadEstimate()
        sendingClips = !clips.isEmpty
        sending = TransferProgress()
        stage = .result
        exporting = true
        sendStopped = false
        readAgain = false
        let update = progressUpdate(run), keys = keys
        let work = Task.detached(priority: .utility) {
            try? looks.missed(missed)
            let client = try await AlbumClient.saved(reviewed, keys: keys)
            let saved = try store.load()
            guard saved.library == reviewed.library, saved.address == reviewed.address, saved.matches(album),
                  saved.sender(for: album) == reviewed.sender(for: album),
                  saved.takeoutZone == reviewed.takeoutZone,
                  saved.policy == settings, saved.sameTransfer(as: reviewed) else { throw TransferError.changed }
            var result = TransferProgress()
            if !transferSelection.isEmpty {
                let now = try source.approved(approved, people: people, policy: settings, history: reviewed)
                try Task.checkCancellation()
                var session = Transfer(client: client, store: store, history: saved, read: { shot in
                    try source.image(shot, network: network || cloud && settings.isFound(shot), includingArchived: settings.includesArchived)
                }, update: update)
                session.allowBackground = clips.isEmpty
                session.gone = now?.gone ?? 0
                let selected = Set(transferSelection.map(\.id))
                let verified = now?.shots.filter { selected.contains($0.id) } ?? transferSelection
                result = try await session.run(verified, expected: album)
            }
            guard !clips.isEmpty else { return result }
            try store.photosDone(result)
            let photos = result
            let checkedFiles: FileVideos?
            if let input {
                guard let videoFiles else { throw TransferError.changed }
                let current = try await FileVideos.scan(input, history: saved, verifying: videoFiles)
                let byID = Dictionary(uniqueKeysWithValues: current.clips.map { ($0.sourceID,$0) })
                guard clips.allSatisfy({ byID[$0.sourceID] == $0 }) else { throw TransferError.changed }
                checkedFiles = current
            } else {
                // One that was deleted or edited since is left out below. It must not stop the others.
                let here = clips.filter { (try? AppleVideos.validate($0)) != nil }
                try AppleVideos.checkLibrary(here.map(\.sourceID), package: source.package)
                checkedFiles = nil
            }
            let transfer = VideoTransfer(client: client, store: store, expected: album, people: people, update: update)
            return try await transfer.run(clips, history: saved, progress: result, validate: {
                if checkedFiles == nil { _ = try AppleVideos.validate($0) }
            }, export: { clip, file in
                if let checkedFiles { return try checkedFiles.export(clip, to: file) }
                try await AppleVideos.export(clip, to: file, network: network) { fraction in
                    var status = photos
                    status.phase = "iCloud · \(Int(fraction * 100))%"
                    update(status)
                }
            })
        }
        observe(work, store: store, reviewed: reviewed)
    }

    /// After a stop: People, with what changed in Photos.
    func readPhotosAgain() async {
        guard stage == .result, sendStopped, !exporting, source != nil else { return }
        (sending, sendStopped, readAgain) = (nil, false, false)
        await refresh()
        if stage == .result { stage = .people }      // Photos could not be read: the page has a button for another try
    }

    /// After a stop: the same preview, with everything that was chosen there.
    func backToPreview() {
        guard stage == .result, sendStopped, !exporting, source != nil, !history.processingOnAlbum else { return }
        (sending, sendStopped, readAgain) = (nil, false, false)
        stage = .preview
        prepareSearch()
    }

    private func progressUpdate(_ run: UUID) -> Transfer.Update {
        { [weak self] value in
            Task { @MainActor in
                guard let self, self.sendID == run, self.exporting else { return }
                self.uploadEstimate.record(value, at: ProcessInfo.processInfo.systemUptime)
                self.sending = value
            }
        }
    }

    private func observe(_ work: Task<TransferProgress, Error>, store: HistoryFile, reviewed: History) {
        let keys = keys
        sender = work
        Task {
            defer {
                exporting = false
                sender = nil
                if stage == .result, let latest = try? store.load(), latest.library == reviewed.library,
                   latest.address == reviewed.address, latest.albumId == reviewed.albumId,
                   latest.generation == reviewed.generation { history = latest }
            }
            do {
                let result = try await work.value
                sending = result
                try? store.finish(result)        // without it the next import only begins earlier
                Task.detached(priority: .utility) { await AlbumClient.deliverReports(store, keys: keys) }
                finishedAlert(result)
            }
            catch {
                sendStopped = true
                if error is CancellationError, sending?.handedOff == true {
                    exporting = false
                    reset()
                } else if source != nil, let problem = error as? ConnectProblem { refused = problem }
                else if case ImportProblem.peopleChanged = error {
                    readAgain = true
                    message = error.localizedDescription
                }
                else if !(error is CancellationError) {
                    if sending?.issue == nil { sending?.issue = error.localizedDescription }
                    message = error.localizedDescription
                }
            }
        }
    }
}

struct AlbumResult: View {
    @ObservedObject var model: Wizard
    let progress: TransferProgress

    var body: some View {
        let result = ImportOutcome(progress: progress, stopped: model.sendStopped,
                                   active: model.exporting, hasClips: model.sendingClips)
        VStack(alignment: .leading, spacing: 16) {
            Text(result.title).font(.system(size: 28, weight: .bold))
            Text([model.album?.album, result.summary].compactMap { $0 }.joined(separator: " · "))
                .foregroundStyle(.secondary).monospacedDigit()
            VStack(alignment: .leading, spacing: 12) {
                if model.exporting {
                    if progress.handedOff {
                        if result.canClose {
                            Label(previewText("Upload complete. You can close Our Days.", "Надсилання завершено. Можна закрити Our Days."),
                                  systemImage: "checkmark.circle.fill").font(.headline).foregroundStyle(.teal)
                        } else {
                            Text(previewText("Keep Our Days open until the album finishes.", "Тримайте Our Days відкритою до завершення обробки."))
                        }
                        Text(previewText("Follow this import here or see the whole album in Admin → Overview.",
                                         "Стежте за цим імпортом тут або за всім альбомом в огляді адміністратора."))
                        if model.notifyOnFinish {
                            Text(previewText("Leave Our Days running in the background for a notification.",
                                             "Залиште Our Days працювати у фоновому режимі, щоб отримати сповіщення."))
                        } else {
                            Button(previewText("Notify me when done while the app is open",
                                               "Сповістити про завершення, поки програму відкрито")) {
                                model.requestFinishAlert()
                            }
                        }
                        if progress.trackingProcessing {
                            let checks = progress.processingStages.reduce(0.0) { $0 + Double($1.total) }
                            if checks > 0 {
                                let done = progress.processingStages.reduce(0.0) { $0 + Double($1.done) }
                                ProgressView(value: done, total: checks)
                                    .progressViewStyle(.linear)
                                    .accessibilityLabel(previewText("Album processing", "Обробка в альбомі"))
                            }
                            processingRows
                            if let seconds = progress.secondsRemaining {
                                let minutes = max(1, Int(ceil(Double(seconds) / 60)))
                                Text(previewText("About \(minutes) min of processing left", "Обробка триватиме ще близько \(minutes) хв"))
                            } else {
                                Text(previewText("Estimating from completed work…", "Оцінюємо час за виконаною роботою…"))
                            }
                        } else if let seconds = progress.secondsRemaining, seconds > 0 {
                            let minutes = max(1, Int(ceil(Double(seconds) / 60)))
                            Text(previewText("Estimated time for remaining checks: about \(minutes) min",
                                             "Орієнтовний час до завершення перевірок: близько \(minutes) хв"))
                        } else if progress.batchDone < progress.batchSize {
                            Text(previewText("Estimating time from completed checks…", "Оцінюємо час за завершеними перевірками…"))
                        } else {
                            Text(previewText("Finishing up in the album…", "Завершуємо імпорт в альбомі…"))
                        }
                    } else if progress.sendingAhead {
                        meter(previewText("Upload progress", "Перебіг надсилання"),
                              progress.uploadDone, progress.total)
                        if !model.sendingClips, let minutes = model.uploadEstimate.minutes {
                            Text(previewText("About \(minutes) min of uploading left", "Надсилання триватиме ще близько \(minutes) хв"))
                        }
                        Text(previewText("Keep Our Days open until the album confirms receipt.",
                                         "Залиште Our Days відкритою, доки альбом не підтвердить отримання."))
                    } else if progress.total > 0 {
                        Text(previewText("Keep Our Days open while files are being sent.", "Тримайте Our Days відкритою під час надсилання."))
                        meter(previewText("Overall progress", "Загальний поступ"), progress.resolved, progress.total)
                    }
                    if progress.handedOff && !progress.trackingProcessing && progress.batchSize > 0 {
                        meter(previewText("Checked by the album", "Перевірено альбомом"), progress.batchDone, progress.batchSize)
                    } else if !progress.handedOff && !progress.sendingAhead && progress.total == 0 {
                        ProgressView().controlSize(.small)
                    }
                    if progress.retrySeconds > 0 {
                        Text(previewText("Connection interrupted. Retrying in \(progress.retrySeconds) s…",
                                         "Зв’язок перервано. Повторимо через \(progress.retrySeconds) с…"))
                    }
                }
                if !model.exporting || progress.resolved > 0 {
                    counts
                }
                if result.finished && !result.reconciled {
                    Text(previewText("Results confirmed for \(result.accounted) of \(progress.total). Check the album before retrying.",
                                     "Підтверджено результати для \(result.accounted) з \(progress.total). Перед повторною спробою перевірте альбом."))
                }
                if progress.gone > 0 {
                    row(previewText("No longer in Photos, or kept out by your rules now", "Уже немає у Фото або тепер виключено правилами"), progress.gone)
                }
                if let issue = progress.issue { Text(issue).fixedSize(horizontal: false, vertical: true) }
                if model.readAgain {
                    Text(ImportProblem.peopleChanged.localizedDescription).fixedSize(horizontal: false, vertical: true)
                }
                if model.sendStopped && model.history.processingOnAlbum {
                    Text(previewText("Files have been handed to the album. Check progress again without sending more files.",
                                     "Файли передано альбому. Перевірте стан ще раз без повторного надсилання."))
                } else if model.sendStopped {
                    Text(progress.received > 0
                         ? previewText("Your choices are kept. What was sent stays in the album.", "Ваш вибір збережено. Надіслане залишається в альбомі.")
                         : previewText("Your choices are kept.", "Ваш вибір збережено."))
                }
                if result.finished && progress.failed > progress.refused && progress.issue == nil {
                    Text(previewText("Check the connection and try the remaining files on your next import.",
                                     "Перевірте з’єднання та повторіть спробу для решти файлів під час наступного імпорту."))
                }
            }.padding(18).importCard()
            if !model.exporting || progress.added > 0, let destination = try? AlbumAddress(model.history.address) {
                Button(previewText("Open album", "Відкрити альбом")) { NSWorkspace.shared.open(destination.url) }
                    .controlSize(.large)
            }
        }.frame(maxWidth: 704, alignment: .leading).frame(maxWidth: .infinity)
    }

    @ViewBuilder private var counts: some View {
        row(previewText("Added", "Додано"), progress.added)
        row(previewText("Already handled by the album", "Уже опрацьовано альбомом"), progress.already)
        row(previewText("Waiting for a parent’s look", "Очікують на перегляд батьками"), progress.waiting)
        if progress.waiting > 0 && !model.sendingClips {
            Text(previewText("Review these photos in Sort imports.", "Перегляньте ці фото в розділі «Розібрати імпорт»."))
        }
        if progress.waiting > 0, model.sendingClips {
            Text(previewText("In the album, photos wait in Sort imports and videos below them, in “Videos to check”.",
                             "В альбомі фото чекають у розділі «Розібрати імпорт», а відео нижче, у «Відео для перевірки»."))
                .fixedSize(horizontal: false, vertical: true)
        }
        if progress.unavailable > progress.edited {
            row(previewText("Unavailable on this Mac", "Недоступно на цьому Mac"), progress.unavailable - progress.edited)
        }
        if progress.edited > 0 {
            row(previewText("Changed in Photos meanwhile, for the next import", "Тим часом змінено у Фото, для наступного імпорту"), progress.edited)
        }
        if progress.failed > 0 {
            row(previewText("Failed", "Не вдалося"), progress.failed)
            if progress.refused > 0 {
                Text(previewText("The album refused \(progress.refused) of these files. Sending the same version again won’t help.",
                                 "Альбом відхилив стільки файлів: \(progress.refused). Повторне надсилання цієї версії не допоможе."))
            }
        }
        if progress.leftOutOfBatch > 0 {
            row(previewText("Left out of the old batch", "Пропущено в попередній партії"), progress.leftOutOfBatch)
            if progress.alreadyReceivedOutsideSelection > 0 {
                row(previewText("Already received by the server", "Уже отримано сервером"), progress.alreadyReceivedOutsideSelection)
                Text(previewText(
                    "The server already received files outside your current selection. The app left that batch unfinished. Ask the album administrator to check those files.",
                    "Сервер уже отримав файли поза поточним вибором. Програма не завершила ту партію. Попросіть адміністратора альбому перевірити ці файли."))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func stageName(_ key: String) -> String {
        switch key {
        case "documents": return previewText("Documents and screenshots", "Документи й знімки екрана")
        case "nudity": return previewText("Privacy", "Приватність")
        case "video": return previewText("Video processing", "Обробка відео")
        case "faces": return previewText("Face recognition", "Розпізнавання облич")
        case "series": return previewText("Similar photos", "Схожі фото")
        default: return previewText("Event covers", "Обкладинки подій")
        }
    }

    private var processingRows: some View {
        VStack(spacing: 10) {
            ForEach(progress.processingStages, id: \.module) { stage in
                HStack(spacing: 10) {
                    let done = stage.done == stage.total && !stage.failed
                    Image(systemName: stage.failed ? "exclamationmark.triangle" :
                           done ? "checkmark.circle.fill" : stage.active ? "clock" : "circle")
                        .foregroundStyle(stage.failed ? Color.orange : done ? Color.teal : Color.secondary)
                    Text(stageName(stage.module))
                    Spacer()
                    Text("\(stage.done.formatted()) / \(stage.total.formatted())").monospacedDigit()
                }
            }
        }
    }

    private func meter(_ label: String, _ done: Int, _ total: Int) -> some View {
        let count = "\(done.formatted()) / \(total.formatted())"
        return VStack(spacing: 5) {
            HStack {
                Text(label)
                Spacer()
                Text(count).monospacedDigit().bold()
            }
            ProgressView(value: Double(min(done, total)), total: Double(max(1, total)))
                .progressViewStyle(.linear)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(label))
        .accessibilityValue(Text(count))
    }

    private func row(_ label: String, _ count: Int) -> some View {
        HStack { Text(label); Spacer(); Text(count, format: .number).bold().monospacedDigit() }
    }
}

func previewText(_ english: String, _ ukrainian: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? ukrainian : english
}
