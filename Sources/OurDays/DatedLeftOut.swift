import AlbumCore
import SwiftUI

/// Says that the chosen days do have more photos, and what keeps them out. Only for Apple Photos: an export has other names.
struct DatedLeftOutNote: View {
    @ObservedObject var model: Wizard

    static func lines(_ left: DatedLeftOut, minimum: Int) -> [String] {
        var lines = [String]()
        if left.withoutFaces > 0 {
            lines.append(previewText("Photos on this Mac has found no person in them: \(left.withoutFaces.formatted())",
                                     "Фото на цьому Mac не знайшло на них людей: \(left.withoutFaces.formatted())"))
        }
        if left.withoutNames > 0 {
            lines.append(previewText("Somebody is there, but without a name in Photos on this Mac: \(left.withoutNames.formatted())",
                                     "Люди є, але без імені у Фото на цьому Mac: \(left.withoutNames.formatted())"))
        }
        if left.tooFew > 0 {
            lines.append(minimum > 1
                ? previewText("Fewer than \(minimum) of the people you include: \(left.tooFew.formatted()). You can change this number in Rules.",
                              "Менше ніж \(minimum) вибраних людей: \(left.tooFew.formatted()). Це число можна змінити в «Правилах».")
                : previewText("Only people you did not include: \(left.tooFew.formatted())",
                              "Лише люди, яких ви не вибрали: \(left.tooFew.formatted())"))
        }
        if left.withoutFaces + left.withoutNames > 0 {
            lines.append(previewText("Each Mac looks for faces by itself, so another device can be ahead. To send them with names, open one in Photos, name the people and come back here. Then go Back to People and press Refresh.",
                                     "Кожен Mac шукає обличчя окремо, тому інший пристрій міг його випередити. Щоб надіслати їх з іменами, відкрийте знімок у Фото, підпишіть людей і поверніться сюди. Потім перейдіть Назад до кроку «Люди» й натисніть «Оновити»."))
        }
        return lines
    }

    @ViewBuilder private var choice: some View {
        let count = model.plan.nameless.count
        if count > 0, !model.history.unfinished, model.search == nil {
            Divider()
            Toggle(previewText("Also send the photos without a name: \(count.formatted())", "Надіслати також фото без імен: \(count.formatted())"),
                   isOn: Binding(get: { model.sendsNameless }, set: { model.includeNameless($0) }))
                .disabled(!model.canChooseNameless)
            Text(model.album == nil
                 ? previewText("Connect the album in Rules first.", "Спершу підключіть альбом у «Правилах».")
                 : model.album?.unlabelledImport != true
                 ? previewText("Update the album first. This version cannot take them.", "Спершу оновіть альбом. Ця версія їх не приймає.")
                 : previewText("The album looks for your family in them, privately. Photos that meet your minimum after recognition can join the family album. The rest wait in Sort imports. Keep out cannot find anybody without a name, so look at the photos first.",
                               "Альбом приватно пошукає на них вашу родину. До родинного альбому можуть потрапити фото, на яких розпізнано потрібну кількість людей. Решта чекатимуть у розділі «Розібрати імпорт». «Виключити» не знаходить людей без імені, тому спершу перегляньте фото."))
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    var body: some View {
        let left = model.plan.dated, examples = model.sendsNameless ? model.plan.nameless.examples : left.examples
        if left.count > 0 || model.sendsNameless && model.plan.nameless.count > 0 {
            VStack(alignment: .leading, spacing: 8) {
                if left.count > 0 {
                    Text(previewText("More photos from the days you chose stay out: \(left.count.formatted())",
                                     "Ще фото за вибрані дні, які не буде надіслано: \(left.count.formatted())")).font(.headline)
                    ForEach(Self.lines(left, minimum: model.policy.minimum), id: \.self) { Text($0).fixedSize(horizontal: false, vertical: true) }
                }
                ScrollView(.horizontal) {
                    HStack(spacing: 6) { ForEach(examples, id: \.id) { LocalThumbnail(id: $0.id, since: model.policy.startDate) } }
                }
                choice
            }
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
        }
    }
}

#if WIZARD_CHECKS
extension WizardChecks {
    /// The switch is off, needs an album that can look for people, is kept with the rules and never changes an unfinished import.
    @MainActor static func checkNamelessChoice(_ base: URL) async throws {
        let w = Wizard(), package = base.appendingPathComponent("Nameless.photoslibrary"), root = base.appendingPathComponent("nameless")
        try FileManager.default.createDirectory(at: package, withIntermediateDirectories: true)
        let store = try HistoryFile(package: package, root: root)
        w.source = SourceLibrary(package: package)
        w.store = store
        w.history = try store.load()
        let day = Date(timeIntervalSince1970: 1_700_000_000)
        func shot(_ id: String, _ cards: Set<String>) -> Shot {
            var shot = Shot(id: id, cards: cards)
            shot.date = day
            shot.revision = day
            shot.nameless = cards.isEmpty
            return shot
        }
        w.library = Catalog(people: [Person(id: "a", name: "A")], shots: [shot("family", ["a"]), shot("new", [])])
        w.policy.rules["a"] = .include
        w.policy.startDate = day
        w.reviewed = true
        w.stage = .rules
        await w.preview()
        precondition(w.stage == .preview && w.plan.ready.map(\.id) == ["family"] && w.plan.nameless.count == 1 && !w.sendsNameless)
        w.includeNameless(true)
        precondition(!w.sendsNameless, "Without an album nobody could look for the family")
        w.album = try JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"contract":2,"members":[],"album":"Example","unlabelledImport":true}"#.utf8))
        w.includeNameless(true)
        precondition(w.sendsNameless && w.plan.ready.count == 2 && w.policy == w.history.policy && w.allowed)
        let kept = try store.load()
        precondition(kept.policy.includeUnlabelled == true)
        w.includeNameless(false)
        precondition(!w.sendsNameless && w.plan.ready.count == 1 && w.policy == w.history.policy)
        w.stage = .rules
        w.includeNameless(true)
        precondition(!w.sendsNameless, "Only beside the number and the pictures")
        print("Photos without a name: off at first, one switch in the preview, kept with the rules")
    }
}
#endif
