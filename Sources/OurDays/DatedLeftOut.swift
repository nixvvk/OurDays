import AlbumCore
import SwiftUI

/// Says that the chosen days do have more photos, and what keeps them out. Only for Apple Photos: an export has other names.
struct DatedLeftOutNote: View {
    let left: DatedLeftOut
    let since: Date?
    let minimum: Int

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
            lines.append(previewText("Each Mac looks for faces by itself, so another device can be ahead. To send them now, open one in Photos, name the people and come back here. Then go Back to People and press Refresh.",
                                     "Кожен Mac шукає обличчя окремо, тому інший пристрій міг його випередити. Щоб надіслати їх зараз, відкрийте знімок у Фото, підпишіть людей і поверніться сюди. Потім перейдіть Назад до кроку «Люди» й натисніть «Оновити»."))
        }
        return lines
    }

    var body: some View {
        if left.count > 0 {
            VStack(alignment: .leading, spacing: 8) {
                Text(previewText("More photos from the days you chose stay out: \(left.count.formatted())",
                                 "Ще фото за вибрані дні, які не буде надіслано: \(left.count.formatted())")).font(.headline)
                ForEach(Self.lines(left, minimum: minimum), id: \.self) { Text($0).fixedSize(horizontal: false, vertical: true) }
                ScrollView(.horizontal) {
                    HStack(spacing: 6) { ForEach(left.examples, id: \.id) { LocalThumbnail(id: $0.id, since: since) } }
                }
            }
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(wizardAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 12))
        }
    }
}
