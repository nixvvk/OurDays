import AlbumCore
import SwiftUI
import AVFoundation

@MainActor
final class ReviewDisplay: ObservableObject {
    @Published var width = 218.0
    @Published var large: ReviewChoices.Item?

    func move(_ step: Int, in items: [ReviewChoices.Item]) {
        guard let large, let i = items.firstIndex(of: large), items.indices.contains(i + step) else { return }
        self.large = items[i + step]
    }
}

struct ReviewGrid: View {
    @ObservedObject var model: Wizard
    @StateObject private var display = ReviewDisplay()
    typealias Item = ReviewChoices.Item

    var body: some View {
        let photos = model.reviewCandidates.map(Item.photo)
        let clips = (model.videos?.ready ?? []).map(Item.video)
        let items = photos + clips
        if !items.isEmpty {
            let excluded = model.reviewChoices?.exclusions ?? []
            let count = excluded.isEmpty ? photos.count : photos.lazy.filter { !excluded.contains($0) }.count
            let movies = excluded.isEmpty ? clips.count : clips.lazy.filter { !excluded.contains($0) }.count
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(previewText("Photos · \(count.formatted())    Videos · \(movies.formatted())",
                                     "Фото · \(count.formatted())    Відео · \(movies.formatted())")).font(.title2.bold())
                    Spacer()
                    Text(previewText("Photo size", "Розмір фото"))
                    Slider(value: $display.width, in: 155...335).frame(width: 136)
                        .accessibilityLabel(previewText("Photo size", "Розмір фото"))
                }
                Text((model.album?.album ?? previewText("Local copies", "Локальні копії")) +
                     (model.chosenDays.isEmpty ? previewText(" · All years", " · Усі роки") : model.chosenDays))
                    .foregroundStyle(.secondary)
                if model.reviewChoices?.reset == true {
                    Text(previewText("Saved choices were damaged, so everything is ticked again — review the photos and videos before sending.",
                                     "Збережений вибір пошкоджено, тож усе знову позначено — перевірте фото й відео перед надсиланням."))
                        .foregroundStyle(wizardWarning).fixedSize(horizontal: false, vertical: true)
                }
                ScrollView {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: display.width), spacing: 9)], spacing: 9) {
                        ForEach(items, id: \.self) { item in
                            tile(item)
                        }
                    }.padding(4)
                }.containerRelativeFrame(.vertical) { height, _ in max(310, height - 220) }
                if let extra = model.search?.sends, extra > 0 {
                    Text(previewText("Also selected by family search · \(extra)", "Додано пошуком родини · \(extra)"))
                }
                Text(previewText("Click a picture to enlarge it. Untick anything you want to leave out.",
                                 "Натисніть зображення, щоб збільшити його. Зніміть позначку з того, що хочете пропустити."))
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: 704).frame(maxWidth: .infinity)
            .sheet(isPresented: Binding(get: { display.large != nil }, set: { if !$0 { display.large = nil } })) {
                if let item = display.large, let index = items.firstIndex(of: item) {
                    viewer(item, index, items)
                } else {
                    Button(previewText("Done", "Готово")) { display.large = nil }.padding()
                }
            }
        }
    }

    private func selection(_ item: Item) -> Binding<Bool> {
        Binding(get: { model.included(item) }, set: { if model.included(item) != $0 { model.toggleReview(item) } })
    }

    private func label(_ item: Item) -> String {
        item.kind == .video ? previewText("Include this video", "Додати це відео") : previewText("Include this photo", "Додати це фото")
    }

    private func tile(_ item: Item) -> some View {
        Button { display.large = item } label: {
            Color.secondary.opacity(0.08).aspectRatio(1.48, contentMode: .fit)
                .overlay {
                    if item.kind == .video && model.fileVideos != nil {
                        VStack {
                            Image(systemName: "film").font(.title)
                            if let date = item.revision { Text(date.formatted(date: .abbreviated, time: .shortened)) }
                        }
                    } else {
                        GeometryReader { tile in
                            LocalThumbnail(id: item.id, since: nil, takeout: model.source?.takeout,
                                           includingArchived: model.policy.includesArchived, side: tile.size.width, flexible: true)
                                .frame(width: tile.size.width, height: tile.size.height)
                        }
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 9))
                .opacity(model.included(item) ? 1 : 0.42)
                .overlay(alignment: .bottomLeading) {
                    if item.kind == .video {
                        Image(systemName: "video.fill").padding(6).foregroundStyle(.white).background(.black.opacity(0.65), in: Capsule()).padding(6)
                    }
                }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(item.kind == .video ? previewText("View video frame", "Переглянути кадр відео") : previewText("Enlarge photo", "Збільшити фото"))
        .overlay(alignment: .topTrailing) {
            Toggle(label(item), isOn: selection(item)).labelsHidden().toggleStyle(.checkbox)
                .controlSize(.large).padding(5).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 7)).padding(6)
        }
    }

    private func viewer(_ item: Item, _ index: Int, _ items: [Item]) -> some View {
        VStack(spacing: 14) {
            HStack {
                Text(previewText("\(index + 1) of \(items.count.formatted())", "\(index + 1) із \(items.count.formatted())")).monospacedDigit()
                Spacer()
                Text(previewText("Use ← and → to browse. Space changes the tick.", "Гортайте стрілками ← і →. Пробіл змінює позначку."))
            }
            Group {
                if item.kind == .video, let files = model.fileVideos {
                    FileFrame(files: files, id: item.id)
                } else {
                    LocalPhoto(id: item.id, cloud: model.download, takeout: model.source?.takeout,
                               includingArchived: model.policy.includesArchived)
                }
            }.id(item).frame(maxWidth: .infinity, maxHeight: .infinity)
            HStack {
                Toggle(label(item), isOn: selection(item)).keyboardShortcut(.space, modifiers: [])
                Spacer()
                Button(previewText("Previous", "Попереднє")) { display.move(-1, in: items) }
                    .keyboardShortcut(.leftArrow, modifiers: []).disabled(index == 0)
                Button(previewText("Next", "Наступне")) { display.move(1, in: items) }
                    .keyboardShortcut(.rightArrow, modifiers: []).disabled(index + 1 == items.count)
                Button(previewText("Done", "Готово")) { display.large = nil }.keyboardShortcut(.cancelAction)
            }
        }.padding(22).frame(width: 840, height: 590)
    }
}

private struct FileFrame: View {
    let files: FileVideos
    let id: String
    @StateObject private var shown = LargePicture()

    var body: some View {
        Group {
            if let image = shown.image { Image(nsImage: image).resizable().scaledToFit() }
            else if shown.missing { Text(previewText("Video frame unavailable.", "Кадр відео недоступний.")) }
            else { ProgressView() }
        }.task(id: id) {
            guard let clip = files.clips.first(where: { $0.sourceID == id }) else { shown.missing = true; return }
            let work = Task.detached(priority: .userInitiated) {
                let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
                defer { try? FileManager.default.removeItem(at: folder) }
                let url = folder.appendingPathComponent("clip.mov")
                try files.export(clip, to: url)
                try Task.checkCancellation()
                let generator = AVAssetImageGenerator(asset: AVURLAsset(url: url))
                generator.appliesPreferredTrackTransform = true
                generator.maximumSize = CGSize(width: 1600, height: 1200)
                return try await generator.image(at: .zero).image
            }
            let frame = await withTaskCancellationHandler { try? await work.value } onCancel: { work.cancel() }
            if let frame { shown.image = NSImage(cgImage: frame, size: .zero) }
            else { shown.missing = true }
        }
    }
}
