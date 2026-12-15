import AlbumCore
import SwiftUI

private final class NameForm: ObservableObject {
    @Published var session: NameReview?
    @Published var name = ""
    @Published var password = ""
    @Published var notice = ""
    @Published var exact = false
    @Published var retry = false
    @Published var checking = false
    @Published var page: NameReview.Page?
    @Published var selected = Set<String>()
    @Published var receipts: [NameReview.Receipt] = []
    @Published var task: Task<Void,Never>?
    @Published var offset = 0

}

struct NameReviewSheet: View {
    let source: SourceLibrary
    let history: History
    let album: AlbumInfo
    let people: [Person]
    let shots: [Shot]
    @Environment(\.dismiss) private var dismiss
    @StateObject private var form = NameForm()

    private var limit: Int { min(2000, album.pageSize ?? 0) }
    private var end: Int { min(form.offset+limit, shots.count) }
    var body: some View {
        VStack(alignment:.leading,spacing:14) {
            HStack {
                Text(previewText("Check for changes", "Перевірити зміни")).font(.title2.bold())
                Spacer()
                if form.task != nil { ProgressView().controlSize(.small) }
                if form.checking {
                    Button(previewText("Stop checking","Зупинити перевірку")) { form.task?.cancel() }
                }
                Button(previewText("Done","Готово")) { dismiss() }.keyboardShortcut(.cancelAction)
                    .disabled(form.task != nil)
            }
            Text(album.album + " · " + history.address).foregroundStyle(.secondary)
            Text(previewText("Update names on photos already here. This never uploads a picture.",
                             "Оновіть імена на фото, які вже є в альбомі. Зображення не надсилаються."))
            if !form.notice.isEmpty {
                Label(form.notice,systemImage:"info.circle").foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            }
            Group {
                if let session = form.session {
                    controls(session)
                    Divider()
                    ScrollView {
                        LazyVStack(alignment:.leading,spacing:10) {
                            if let page = form.page { choices(page,session:session) }
                            if !form.receipts.isEmpty {
                                Text(previewText("Your recent approvals","Ваші останні підтвердження")).font(.headline)
                                ForEach(form.receipts,id:\.operation) { receipt in
                                    HStack {
                                        Text("\(receipt.operation.prefix(8)) · " +
                                             previewText("\(receipt.names) names · \(receipt.links) matches",
                                                         "Імен — \(receipt.names) · Збігів — \(receipt.links)"))
                                        Spacer()
                                        if receipt.undone == true { Text(previewText("Undone","Скасовано")) }
                                        else {
                                            Button(previewText("Undo","Скасувати")) {
                                                run {
                                                    try await session.undo(receipt.operation)
                                                    clear()
                                                    form.notice = previewText("Approval undone.","Підтвердження скасовано.")
                                                    form.receipts = try await session.history()
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                } else {
                    TextField(previewText("Administrator name, if used","Ім’я адміністратора, якщо є"),text:$form.name)
                    SecureField(previewText("Administrator password","Пароль адміністратора"),text:$form.password)
                    Button(previewText("Sign in to this album","Увійти до цього альбому")) {
                        run {
                            defer { form.password = "" }
                            let client = try NameReview(address:history.address,album:album)
                            try await client.login(name:form.name,password:form.password)
                            form.session = client
                            form.receipts = try await client.history()
                        }
                    }.disabled(form.password.isEmpty).buttonStyle(.borderedProminent)
                }
            }.disabled(form.task != nil)
            Spacer(minLength:0)
        }
        .padding(24).frame(width:610,height:540,alignment:.topLeading)
        .interactiveDismissDisabled(form.task != nil)
        .onDisappear {
            form.task?.cancel()
            form.password = ""
            if let session = form.session { Task { await session.close() } }
        }
    }

    @ViewBuilder private func controls(_ session: NameReview) -> some View {
        if form.retry {
            Button(previewText("Retry the same approval","Повторити це підтвердження")) {
                run { try await saved(session.retry(verify:{ [source,shots,people,history] in
                            try source.verify(selection:shots,people:people,policy:history.policy,history:history)
                        }),session) }
            }
        } else {
            Text(previewText("Shares photo and library IDs, edit dates and the names you matched. Keep out applies first.",
                             "Спочатку виключаємо позначені фото. Надсилаємо ідентифікатори фото й медіатеки, дати змін і зіставлені імена."))
            if album.updateModes?.contains("exact") == true {
                Toggle(previewText("New Mac? Compare exact file hashes from this Mac only. No iCloud downloads.",
                                   "Новий Mac? Зіставити контрольні суми файлів на цьому Mac без завантаження з iCloud."),
                       isOn:$form.exact).onChange(of:form.exact) { _,_ in clear() }
            }
            HStack {
                Button(previewText("Check \(form.offset+1)–\(end) of \(shots.count)", "Перевірити \(form.offset+1)–\(end) з \(shots.count)")) {
                    run {
                        clear()
                        form.checking = true
                        defer { form.checking = false }
                        let local: @Sendable (Shot) throws -> Data? = { [source] shot in
                            do { return try source.image(shot,network:false).bytes }
                            catch ImportProblem.notLocal { return nil }
                            catch ImportProblem.noImage { return nil }
                        }
                        form.page = try await session.preview(Array(shots[form.offset..<end]),history:history,
                                                         local:form.exact ? local : nil,verify:{ [source,shots,people,history] in
                            try source.verify(selection:shots,people:people,policy:history.policy,history:history)
                        })
                    }
                }.buttonStyle(.borderedProminent)
                if form.offset > 0 { Button(previewText("Previous","Попередні")) { clear(); form.offset -= limit } }
                if end < shots.count { Button(previewText("Next","Наступні")) { clear(); form.offset += limit } }
                Spacer()
                Button(previewText("History","Історія")) { run { clear(); form.receipts = try await session.history() } }
            }
        }
    }

    @ViewBuilder private func choices(_ page: NameReview.Page, session: NameReview) -> some View {
        let count = { (state:String) in page.results.filter { $0.status == state }.count }
        Text(previewText("\(count("unchanged")) unchanged · \(count("review")) need review · \(count("unverified")) unverified",
                         "Без змін — \(count("unchanged")) · Перевірити — \(count("review")) · Не підтверджено — \(count("unverified"))"))
        let options = page.results.filter { $0.ref != nil }
        if !options.isEmpty {
            HStack {
                Button(previewText("Select all","Вибрати всі")) { form.selected = Set(options.compactMap(\.ref)) }
                Button(previewText("Clear","Зняти вибір")) { form.selected.removeAll() }
                Spacer()
                Button(previewText("Approve \(form.selected.count)","Підтвердити \(form.selected.count)")) {
                    run {
                        form.retry = true
                        try await saved(session.approve(form.selected,verify:{ [source,shots,people,history] in
                            try source.verify(selection:shots,people:people,policy:history.policy,history:history)
                        }),session)
                    }
                }.disabled(form.selected.isEmpty)
            }
            ForEach(options,id:\.index) { row in
                if let ref = row.ref {
                    let shot = shots[form.offset+row.index]
                    HStack {
                        LocalThumbnail(id:shot.id,since:history.policy.startDate).id(shot.id)
                        Toggle(isOn:Binding(get:{ form.selected.contains(ref) }, set:{
                            if $0 { form.selected.insert(ref) } else { form.selected.remove(ref) }
                        })) {
                            VStack(alignment:.leading) {
                                if let date = shot.date { Text(date,style:.date).foregroundStyle(.secondary) }
                                Text(album.members.filter { row.members?.contains($0.id) == true }.map(\.name).joined(separator:", "))
                                if row.link == true { Text(previewText("Remember this match","Запам’ятати цей збіг")) }
                            }
                        }
                    }
                }
            }.disabled(form.retry)
        }
    }

    private func clear() { form.page = nil; form.selected.removeAll(); form.retry = false; form.notice = "" }
    private func saved(_ receipt: NameReview.Receipt, _ session: NameReview) async throws {
        clear()
        form.notice = receipt.undone == true ? previewText("Already undone.","Уже скасовано.") :
            previewText("Saved \(receipt.names) names and \(receipt.links) matches.","Збережено імен — \(receipt.names), збігів — \(receipt.links).")
        form.receipts = try await session.history()
    }

    private func run(_ action: @escaping @MainActor () async throws -> Void) {
        guard form.task == nil else { return }
        form.notice = ""
        form.task = Task { @MainActor in
            defer { form.task = nil }
            do { try await action() }
            catch is CancellationError { clear() }
            catch {
                if form.retry {
                    form.page = nil
                    form.notice = previewText("Result unknown. Retry or reopen History before checking again.",
                                         "Результат невідомий. Повторіть або відкрийте історію перед новою перевіркою.")
                    if let session = form.session, let latest = try? await session.history() { form.receipts = latest }
                } else {
                    form.notice = previewText("Check your sign-in and connection. If the selection changed, reconnect in Rules.",
                                         "Перевірте дані для входу й з’єднання. Якщо вибір змінився, під’єднайтеся знову в правилах.")
                }
            }
        }
    }
}
