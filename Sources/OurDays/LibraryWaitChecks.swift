#if WIZARD_CHECKS
import Foundation

extension WizardChecks {
    @MainActor static func checkLibraryWait() async throws {
        let wait = LibraryWait()
        wait.begin(delay: .milliseconds(5))
        precondition(wait.reading && !wait.slow)
        var gate: CheckedContinuation<Int, Never>?
        let first = Task {
            try await wait.wait {
                await withCheckedContinuation { gate = $0 }
            }
        }
        for _ in 0..<200 {
            if gate != nil && wait.slow { break }
            try await Task.sleep(for: .milliseconds(5))
        }
        precondition(wait.slow && gate != nil)
        wait.stop()
        wait.stop()
        do {
            _ = try await first.value
            preconditionFailure("Stop should return before the library does")
        } catch is CancellationError {}
        wait.finish()
        precondition(!wait.reading && !wait.slow)

        wait.begin()
        let retry = try await wait.wait {
            gate?.resume(returning: 1)
            await Task.yield()
            return 2
        }
        precondition(retry == 2 && !wait.slow)
        wait.finish()
    }
}
#endif
