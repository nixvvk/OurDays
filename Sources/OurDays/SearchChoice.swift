import AlbumCore
import SwiftUI

extension History {
    var repeatPhotos: Bool { nextStart(for: .photos) != nil || sentPhotos }
    var searchByDefault: Bool { policy.includeUnlabelled == true || (search?.on ?? repeatPhotos) }
}

extension Wizard {
    func setSearchBeforeCheck(_ enabled: Bool) {
        guard offersSearchBeforeCheck, !exporting, !connecting, stage != .preview else { return }
        var memory = history.search ?? SearchMemory()
        memory.on = enabled
        if !enabled {
            memory.ticked = nil
            policy.found = nil
            policy.includeUnlabelled = nil
        }
        // Preview saves this together with the other settings before any lookup.
        history.search = memory
    }
}

struct SearchChoice: View {
    @Binding var enabled: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Toggle(previewText("Find family in photos without names", "Знайти родину на фото без імен"), isOn: $enabled)
            Text(previewText("When on, the check can send small copies of unnamed photos to your album. You choose what to send in full.",
                             "Якщо ввімкнено, під час перевірки до альбому можуть надсилатися малі копії фото без імен. Ви обираєте, що надсилати в повному розмірі."))
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct CheckSearchChoice: View {
    @ObservedObject var model: Wizard

    var body: some View {
        if model.offersSearchBeforeCheck {
            SearchChoice(enabled: Binding(get: { model.maySearchDuringCheck }, set: model.setSearchBeforeCheck))
        }
    }
}
