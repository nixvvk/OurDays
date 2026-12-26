import CryptoKit
import Foundation

/// What an answer depends on besides the photo.
struct LookScope: Codable, Equatable, Sendable {
    let album: String
    let people: LookFor
    /// Those of `people` whom the album could find then.
    let known: [String]
    /// By which rule the album was unsure. nil: before it said so.
    let rule: Int?

    init(album: String, people: LookFor, known: Set<String>, rule: Int? = nil) {
        (self.album, self.people, self.rule) = (album, people, rule)
        self.known = known.intersection(people.members + people.keepOut).sorted()
    }

    var name: String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return SHA256.hash(data: (try? encoder.encode(self)) ?? Data()).prefix(8).map { String(format: "%02x", $0) }.joined()
    }

    /// Whether an answer from the scope `old` still holds. When the album has learned somebody new, "no" and "unsure" are worth another
    /// question. "family" is not, unless the new one is somebody to keep out. Another rule of the album changes only "unsure".
    func keeps(_ answer: LookAnswer, from old: LookScope) -> Bool {
        guard album == old.album, people == old.people, answer != .unsure || rule == old.rule else { return false }
        let new = Set(known).subtracting(old.known)
        return new.isEmpty || answer == .family && new.isDisjoint(with: people.keepOut)
    }
}

/// The answers about photos without names, in a file beside the history. One line for each, written at once, so that a pass goes on
/// after a stop. It holds the ids of photos in this library, codes of people and single words. No picture and no face print.
public struct LookList: Sendable {
    struct Line: Codable {
        var id: String?, revision: Double?, answer: LookAnswer?, tries: Int?
        var scope: String
        var means: LookScope?       // once for each scope, before its first answer
    }

    struct Answers {
        fileprivate(set) var lines = [String: Line](), scopes = [String: LookScope]()

        private func line(_ shot: Shot) -> Line? {
            lines[shot.id].flatMap { $0.revision == LookList.version(shot) ? $0 : nil }
        }

        /// How often the face reader failed on this version of the photo.
        func tries(_ shot: Shot) -> Int { line(shot).map { $0.answer == .failed ? $0.tries ?? 1 : 0 } ?? 0 }

        /// How many imports did not find this version on this Mac.
        func misses(_ shot: Shot) -> Int { line(shot).map { $0.answer == .away ? $0.tries ?? 1 : 0 } ?? 0 }

        /// nil: ask.
        func answer(_ shot: Shot, _ now: LookScope) -> LookAnswer? {
            guard let line = line(shot), let answer = line.answer else { return nil }
            switch answer {
            case .nobody, .refused: return answer                   // until the photo changes
            case .away: return nil
            case .failed: return line.tries ?? 1 >= 2 ? answer : nil
            case .family, .unsure, .no: return scopes[line.scope].map { now.keeps(answer, from: $0) } == true ? answer : nil
            }
        }
    }

    package let file: URL

    static func version(_ shot: Shot) -> Double { (shot.revision ?? shot.date)?.timeIntervalSince1970 ?? 0 }

    func load() throws -> Answers {
        var answers = Answers(), count = 0, damaged = false
        guard let data = try? Data(contentsOf: file) else { return answers }
        for text in data.split(separator: 10) {
            // The last line can be cut off. Its photo is asked about again.
            guard let line = try? JSONDecoder().decode(Line.self, from: text) else { damaged = true; continue }
            count += 1
            if let means = line.means { answers.scopes[line.scope] = means }
            if let id = line.id { answers.lines[id] = line }
        }
        if damaged || data.last != 10 || count > 2 * answers.lines.count + 100 { try rewrite(&answers) }
        return answers
    }

    func add(_ found: [(Shot, LookAnswer)], _ scope: LookScope, to answers: inout Answers) throws {
        let name = scope.name
        let first = answers.scopes[name] == nil ? [Line(scope: name, means: scope)] : []
        try append(first + found.map { shot, answer in
            Line(id: shot.id, revision: Self.version(shot), answer: answer, tries: answer == .failed ? answers.tries(shot) + 1 : nil, scope: name)
        }, to: &answers)
    }

    func append(_ lines: [Line], to answers: inout Answers) throws {
        var text = Data()
        let encoder = JSONEncoder()
        for line in lines {
            text += try encoder.encode(line) + [10]
            if let means = line.means { answers.scopes[line.scope] = means }
            if let id = line.id { answers.lines[id] = line }
        }
        if !FileManager.default.fileExists(atPath: file.path) {
            guard FileManager.default.createFile(atPath: file.path, contents: nil, attributes: [.posixPermissions: 0o600]) else { throw CocoaError(.fileWriteUnknown) }
        }
        let handle = try FileHandle(forWritingTo: file)
        defer { try? handle.close() }
        try handle.seekToEnd()
        try handle.write(contentsOf: text)
    }

    /// Without the lines that later ones replaced.
    private func rewrite(_ answers: inout Answers) throws {
        let used = Set(answers.lines.values.map(\.scope))
        answers.scopes = answers.scopes.filter { used.contains($0.key) }
        var text = Data()
        for (name, scope) in answers.scopes.sorted(by: { $0.key < $1.key }) { text += try JSONEncoder().encode(Line(scope: name, means: scope)) + [10] }
        for (_, line) in answers.lines.sorted(by: { $0.key < $1.key }) { text += try JSONEncoder().encode(line) + [10] }
        try text.write(to: file, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }
}

extension HistoryFile {
    /// Beside the history, like the reports.
    public var looks: LookList { LookList(file: file.deletingPathExtension().appendingPathExtension("looks.jsonl")) }
}
