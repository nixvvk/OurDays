import SwiftUI

/// A system prompt or a PhotoKit call may outlive Stop. Release the wizard
/// immediately, and let only the current read deliver a result.
@MainActor
final class LibraryWait: ObservableObject {
    @Published private(set) var slow = false
    @Published private(set) var reading = false
    private var timer: Task<Void, Never>?
    private var interrupt: (() -> Void)?

    func begin(delay: Duration = .seconds(20)) {
        guard !reading else { return }
        reading = true
        timer = Task { [weak self] in
            do { try await Task.sleep(for: delay) } catch { return }
            guard !Task.isCancelled else { return }
            self?.slow = true
        }
    }

    func finish() {
        timer?.cancel()
        timer = nil
        slow = false
        reading = false
    }

    func stop() {
        interrupt?()
    }

    func wait<T>(_ operation: @escaping @MainActor () async throws -> T) async throws -> T {
        try await withCheckedThrowingContinuation { continuation in
            let worker = Task {
                let result: Result<T, Error>
                do {
                    try Task.checkCancellation()
                    result = .success(try await operation())
                } catch { result = .failure(error) }
                guard !Task.isCancelled else { return }
                interrupt = nil
                continuation.resume(with: result)
            }
            interrupt = { [weak self] in
                self?.interrupt = nil
                worker.cancel()
                continuation.resume(throwing: CancellationError())
            }
        }
    }
}

struct LibraryProgress: View {
    @ObservedObject var wait: LibraryWait
    let looking: Bool

    var body: some View {
        VStack(spacing: 14) {
            ProgressView(looking ? previewText("Looking for new photos…", "Шукаємо нові фото…")
                         : previewText("Reading the local People index…", "Читання локального індексу людей…"))
            if wait.slow {
                Text(previewText("A large library can take a few minutes. Look for a macOS permission request. In System Settings → Privacy & Security → Photos, allow Our Days full access. If the library still won’t open, restart your Mac and try again.",
                                 "Велика медіатека може відкриватися кілька хвилин. Перевірте, чи macOS очікує на дозвіл. У Системних параметрах → Приватність і безпека → Фото надайте Our Days повний доступ. Якщо медіатека не відкривається, перезапустіть Mac і спробуйте ще раз."))
                    .frame(maxWidth: 480)
                    .multilineTextAlignment(.center)
            }
            if wait.reading {
                Button(previewText("Stop", "Зупинити")) { wait.stop() }
            }
        }.frame(maxWidth: .infinity)
    }
}
