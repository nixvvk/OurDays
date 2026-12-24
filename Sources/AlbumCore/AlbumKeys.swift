import Foundation
import Security

/// What this computer keeps for one album. Only in the Keychain: never in the history file, a log or an error text.
public struct AlbumKey: Codable, Equatable, Sendable {
    struct Connection: Codable, Equatable, Sendable {
        let key: Hidden
        /// Of the album's own certificate. Empty when the album had HTTPS that this Mac trusts anyway.
        let fingerprint: String
        let id, member: String
    }
    /// A code was sent and the answer is not there yet. The same code needs the same key again.
    struct Trial: Codable, Equatable, Sendable { let key, proof: Hidden }

    var connection: Connection?
    var trial: Trial?
    /// The album took the key back. Nothing is sent without a name until the person decides that.
    var ended: Bool?

    var decides: Bool { connection != nil || ended == true }

    /// Invented, for scripts/check-connect.py.
    package static let sample = AlbumKey(connection: Connection(key: Hidden("invented"), fingerprint: "", id: "one", member: "anna"))
    package static let other = AlbumKey(ended: true)
}

public protocol AlbumKeys: Sendable {
    func read(_ albumId: String) throws -> AlbumKey?
    /// nil: forget everything about this album.
    func write(_ value: AlbumKey?, for albumId: String) throws
}

public struct KeychainKeys: AlbumKeys {
    let service: String
    public init(service: String = "OurDays album") { self.service = service }

    private func query(_ albumId: String) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: albumId]
    }

    public func read(_ albumId: String) throws -> AlbumKey? {
        var found: CFTypeRef?
        let status = SecItemCopyMatching(query(albumId).merging([kSecReturnData: true]) { $1 } as CFDictionary, &found)
        switch status {
        case errSecSuccess:
            guard let data = found as? Data, let value = try? JSONDecoder().decode(AlbumKey.self, from: data) else { throw ConnectProblem.keychain }
            return value
        // Without a Keychain there cannot be a key either.
        case errSecItemNotFound, errSecNoSuchKeychain, errSecNoDefaultKeychain: return nil
        default: throw ConnectProblem.keychain
        }
    }

    public func write(_ value: AlbumKey?, for albumId: String) throws {
        guard let value else {
            guard [errSecSuccess, errSecItemNotFound].contains(SecItemDelete(query(albumId) as CFDictionary)) else { throw ConnectProblem.keychain }
            return
        }
        let data = try JSONEncoder().encode(value)
        var status = SecItemUpdate(query(albumId) as CFDictionary, [kSecValueData: data] as CFDictionary)
        if status == errSecItemNotFound {
            let item: [CFString: Any] = [kSecValueData: data, kSecAttrSynchronizable: false, kSecAttrLabel: "Our Days"]
            status = SecItemAdd(query(albumId).merging(item) { $1 } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw ConnectProblem.keychain }
    }
}
