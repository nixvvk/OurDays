import AlbumCore
import Foundation
import Photos

extension Wizard {
    func measureAvailability() async {
        guard let report = check, let package = checkPackage, report.failedCheck == 0, probe == nil else { return }
        availabilityProgress = "Checking the active library…"
        defer { availabilityProgress = nil; probe = nil }
        let update: @Sendable (Int, Int) -> Void = { [weak self] checked, total in
            Task { @MainActor in
                guard let self, self.probe != nil else { return }
                self.availabilityProgress = "Checking \(checked.formatted()) of \(total.formatted())"
            }
        }
        let work = Task.detached(priority: .utility) { () throws -> LibraryCheck in
            let start = ProcessInfo.processInfo.systemUptime
            let catalog = try SourceLibrary(package: package).scan()
            var result = report
            result.startAvailability()
            for item in catalog.shots {
                try Task.checkCancellation()
                if result.checkedStills.isMultiple(of: 25) { update(result.checkedStills, catalog.shots.count) }
                let state = try autoreleasepool { try SourceLibrary.availability(item) }
                result.record(state)
            }
            try Task.checkCancellation()
            result.availabilitySeconds = ((ProcessInfo.processInfo.systemUptime - start) * 100).rounded() / 100
            return result
        }
        probe = work
        do { check = try await work.value }
        catch is CancellationError { return }
        catch {
            var failed = report
            failed.failedCheck = 7
            check = failed
        }
    }
}

extension SourceLibrary {
    // Ask for exactly what the importer needs. Do not retain, decode, log
    // or write the data. A generic read failure is not proof of cloud storage.
    static func availability(_ item: Shot) throws -> LibraryCheck.Availability {
        guard PHPhotoLibrary.authorizationStatus(for: .readWrite) == .authorized else { throw ImportProblem.access }
        guard let asset = PHAsset.fetchAssets(withLocalIdentifiers: [item.id], options: nil).firstObject,
              !asset.isHidden, asset.modificationDate == item.revision else { throw ImportProblem.changed }
        let options = PHImageRequestOptions()
        options.isNetworkAccessAllowed = false
        options.isSynchronous = true
        options.version = .current
        options.deliveryMode = .highQualityFormat
        var state = LibraryCheck.Availability.unknown
        PHImageManager.default().requestImageDataAndOrientation(for: asset, options: options) { data, _, _, info in
            let error = info?[PHImageErrorKey] as? NSError
            if let data, !data.isEmpty { state = .local }
            else if (info?[PHImageResultIsInCloudKey] as? Bool) == true ||
                (error?.domain == PHPhotosErrorDomain && error?.code == PHPhotosError.Code.networkAccessRequired.rawValue) {
                state = .requiresNetwork
            }
        }
        return state
    }
}
