import CommonCrypto
import CryptoKit
import Foundation

// A computer connects with the code of an administrator (docs/plans/preview-6-people-contract.md, section 2).
// The album and the Windows app have the same rules: all of them are checked with Fixtures/ImportConnect.json.

/// A key or a proof. Printing it, also inside something else, shows nothing.
public struct Hidden: Codable, Equatable, Sendable, CustomStringConvertible, CustomDebugStringConvertible, CustomReflectable {
    let text: String
    init(_ text: String) { self.text = text }
    public init(from decoder: Decoder) throws { text = try decoder.singleValueContainer().decode(String.self) }
    public func encode(to encoder: Encoder) throws {
        var place = encoder.singleValueContainer()
        try place.encode(text)
    }
    public var description: String { "(hidden)" }
    public var debugDescription: String { description }
    public var customMirror: Mirror { Mirror(self, children: []) }
}

package enum ConnectCode {
    static let rounds: UInt32 = 600_000
    static let nameLength = 60          // Unicode code points, as the album counts them

    /// The 12 digits, also when somebody typed them in groups. nil: this is no code.
    package static func digits(_ typed: String) -> String? {
        let digits = typed.filter { !$0.isWhitespace && $0 != "-" }
        return digits.utf8.count == 12 && digits.utf8.allSatisfy { (48...57).contains($0) } ? digits : nil
    }

    static func makeKey() -> Hidden {
        let bytes = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }
        return Hidden(bytes.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: ""))
    }

    package static func keyHash(_ key: String) -> String { hex(SHA256.hash(data: Data(key.utf8))) }

    /// `fingerprint`: of the certificate that this app saw. A computer in between has another one, and gets another secret.
    package static func secret(code: String, albumId: String, fingerprint: String) throws -> SymmetricKey {
        let salt = Array("ourdays-connect-1\n\(albumId)\n\(fingerprint)".utf8)
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), code, code.utf8.count, salt, salt.count,
                                          CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), rounds, &bytes, bytes.count)
        guard status == kCCSuccess else { throw ConnectProblem.code }
        return SymmetricKey(data: bytes)
    }

    package static func appProof(_ secret: SymmetricKey, keyHash: String) -> String {
        hex(HMAC<SHA256>.authenticationCode(for: Data("app\n\(keyHash)".utf8), using: secret))
    }

    package static func isAlbum(_ proof: String, _ secret: SymmetricKey, keyHash: String, connection: String, member: String) -> Bool {
        guard let bytes = bytes(proof) else { return false }
        return HMAC<SHA256>.isValidAuthenticationCode(bytes, authenticating: Data("album\n\(keyHash)\n\(connection)\n\(member)".utf8), using: secret)
    }

    /// The computer's name as the album takes it: no control characters, no line ends, nothing that turns the direction of the text.
    package static func name(_ computer: String) -> String {
        var kept = String.UnicodeScalarView()
        for mark in computer.unicodeScalars {
            switch mark.properties.generalCategory {
            case .control, .surrogate, .lineSeparator, .paragraphSeparator: continue
            default: break
            }
            guard !(0x202A...0x202E).contains(mark.value), !(0x2066...0x2069).contains(mark.value) else { continue }
            kept.append(mark)
        }
        let trimmed = String(kept).trimmingCharacters(in: .whitespacesAndNewlines)
        return String(String.UnicodeScalarView(trimmed.unicodeScalars.prefix(nameLength))).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func hex<Bytes: Sequence>(_ bytes: Bytes) -> String where Bytes.Element == UInt8 {
        bytes.map { String(format: "%02x", $0) }.joined()
    }

    static func isHex(_ text: String, _ count: Int) -> Bool {
        text.utf8.count == count && text.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    private static func bytes(_ text: String) -> Data? {
        guard isHex(text, 64) else { return nil }
        let digits = Array(text)
        return Data(stride(from: 0, to: digits.count, by: 2).compactMap { UInt8(String(digits[$0...$0 + 1]), radix: 16) })
    }
}

/// Why a connected computer sends nothing. None of these texts holds a code, a key or an address.
public enum ConnectProblem: LocalizedError, Equatable, Sendable {
    case code, tooMany, notOffered, silent, otherAlbum, ended, waiting, keychain

    public var errorDescription: String? {
        switch self {
        case .code: transferText("This code is not valid. Check the 12 digits, or ask an administrator for a new code.",
                                 "Цей код не підходить. Перевірте 12 цифр або попросіть в адміністратора новий код.")
        case .tooMany: transferText("Too many wrong codes. Try again in 15 minutes.", "Забагато неправильних кодів. Спробуйте за 15 хвилин.")
        case .notOffered: transferText("This album does not take a code yet. An administrator makes it on the album’s page.",
                                       "Цей альбом ще не приймає кодів. Код створює адміністратор на сторінці альбому.")
        case .silent: transferText("The album does not answer over the encrypted connection of this computer. Nothing was sent. Try again later, or ask an administrator for a new code.",
                                   "Альбом не відповідає через зашифроване з’єднання цього комп’ютера. Нічого не надіслано. Спробуйте пізніше або попросіть в адміністратора новий код.")
        case .otherAlbum: transferText("This is not the album that this computer was connected to, or the album was restored. Nothing was sent. Ask an administrator for a new code.",
                                       "Це не той альбом, до якого під’єднано цей комп’ютер, або альбом відновили з копії. Нічого не надіслано. Попросіть в адміністратора новий код.")
        case .ended: transferText("This computer is no longer connected to the album. Ask an administrator for a new code.",
                                  "Цей комп’ютер більше не під’єднано до альбому. Попросіть в адміністратора новий код.")
        case .waiting: transferText("The album was restored. An administrator has to let this computer send again.",
                                    "Альбом відновили з копії. Адміністратор має знову дозволити цьому комп’ютеру надсилати.")
        case .keychain: transferText("The Mac did not open its Keychain, where the key for the album is kept. Nothing was sent. Try again and allow the access.",
                                     "Mac не відкрив «В’язку ключів», де зберігається ключ до альбому. Нічого не надіслано. Спробуйте ще раз і дозвольте доступ.")
        }
    }
}
