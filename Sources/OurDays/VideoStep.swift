import AlbumCore
import SwiftUI

/// What is missing before the preview, in the order in which a person meets it. Most of it is about videos.
enum VideoStep: Equatable {
    case photosFirst, address, connect, oldAlbum, mismatch, refused(String), twoPeople, consent, folder, ready

    /// The part of the page that answers it. Rules scrolls there.
    var place: String? {
        switch self {
        case .photosFirst, .ready: nil
        case .address, .connect: "video-connection"
        case .oldAlbum, .mismatch, .refused: "video-note"
        case .twoPeople: "video-people"
        case .consent: "video-consent"
        case .folder: "folder-check"
        }
    }

    /// One short line beside the Preview button, which is always in sight.
    var hint: String {
        switch self {
        case .photosFirst: previewText("Finish the photo import first.", "Спочатку завершіть імпорт фото.")
        case .address: previewText("Enter the album address and press Connect.", "Введіть адресу альбому й натисніть «Під’єднатися».")
        case .connect: previewText("Press Connect to go on.", "Щоб продовжити, натисніть «Під’єднатися».")
        case .oldAlbum: previewText("The album needs an update for videos.", "Для відео альбом потрібно оновити.")
        case .mismatch: previewText("The app needs an update for this album.", "Для цього альбому потрібно оновити програму.")
        case .refused: previewText("The album takes no videos now. See why.", "Альбом зараз не приймає відео. Чому?")
        case .twoPeople: previewText("Choose “At least one” to go on.", "Щоб продовжити, виберіть «Принаймні одна».")
        case .consent: previewText("Tick the box above to go on.", "Щоб продовжити, поставте позначку вище.")
        case .folder: previewText("Check the folder and tick its box above.", "Перевірте папку й поставте позначку вище.")
        case .ready: previewText("Ready. Nothing is sent before Start.", "Готово. До початку нічого не буде надіслано.")
        }
    }

    /// The same on the page, where there is room for the reason.
    var note: String {
        switch self {
        case .photosFirst: previewText("Finish the photo import before adding videos.", "Завершіть імпорт фото перед додаванням відео.")
        case .address, .connect: previewText("Connect to your album to send videos.", "Щоб надіслати відео, під’єднайтеся до альбому.")
        case .oldAlbum: previewText("This album does not take videos yet. Update the album to Preview 5, then press Refresh.",
                                    "Цей альбом ще не приймає відео. Оновіть альбом до Preview 5, а потім натисніть «Оновити».")
        case .mismatch: previewText("This app is too old to send videos to this album. Update the app.",
                                    "Ця програма застаріла для надсилання відео в цей альбом. Оновіть програму.")
        case .refused(let reason): reason
        case .twoPeople: previewText("This album cannot apply “At least two” to videos. Choose “At least one”.",
                                     "Цей альбом не може застосувати правило «Принаймні дві» до відео. Виберіть «Принаймні одна».")
        case .consent, .folder, .ready: ""
        }
    }
}

extension Wizard {
    var videoStep: VideoStep {
        if history.unfinished { return .photosFirst }
        guard let album else { return address.trimmingCharacters(in: .whitespaces).isEmpty ? .address : .connect }
        guard let limits = album.video else { return album.videoUnavailable.map(VideoStep.refused) ?? .oldAlbum }
        if !limits.supported { return .mismatch }
        if !videoEnabled { return .twoPeople }
        return videoConsent ? .ready : .consent
    }

    /// Beside Preview, only what keeps it grey: photos can also be prepared without an album.
    var videoHint: VideoStep? {
        guard stage == .rules, !choosingMedia else { return nil }
        if wantsVideos, videoOnly || videoStep == .consent { return videoStep }
        return plainFolder && !reviewed ? .folder : nil
    }
}

struct VideoHint: View {
    @ObservedObject var model: Wizard

    var body: some View {
        if let step = model.videoHint {
            if let place = step.place {
                Button { model.videoPlace = place } label: {
                    Label(step.hint, systemImage: "arrow.up.circle").multilineTextAlignment(.leading)
                }
                .buttonStyle(.plain).bold().foregroundStyle(wizardWarning)
                .help(previewText("Show it on the page", "Показати на сторінці"))
            } else {
                Text(step.hint).multilineTextAlignment(.trailing)
            }
        }
    }
}
