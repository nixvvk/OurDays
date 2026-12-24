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
    /// Where this computer reached the album. Another album that answers there gets nothing: anybody in the home network could be it.
    var addresses = [String]()

    package var places: [String] { addresses }
    var decides: Bool { connection != nil || ended == true }

    /// Invented, for scripts/check-connect.py.
    package static let sample = AlbumKey(connection: Connection(key: Hidden("invented"), fingerprint: "", id: "one", member: "anna"))
    package static let other = AlbumKey(ended: true, addresses: ["http://127.0.0.1:1"])
}

public protocol AlbumKeys: Sendable {
    func read(_ albumId: String) throws -> AlbumKey?
    /// nil: forget everything about this album.
    func write(_ value: AlbumKey?, for albumId: String) throws
    /// The addresses of every album with an entry. It has to work without asking the person, also when `read` does not.
    func addresses() throws -> [String: [String]]
}

extension AlbumKeys {
    func connected(at address: AlbumAddress) throws -> [String] {
        try addresses().filter { $0.value.contains(address.place) }.map(\.key)
    }

    /// The person or a proven code said that another album is at this address now.
    func forget(_ address: AlbumAddress, except albumId: String?) throws {
        for old in try connected(at: address) where old != albumId {
            var value = try held(old)
            value.addresses.removeAll { $0 == address.place }
            try write(value, for: old)
        }
    }

    /// An entry that this app must not open, because the person refused or another app wrote it, counts as a key that was taken back.
    /// It is replaced, so that a new code always helps.
    func held(_ albumId: String) throws -> AlbumKey {
        do { return try read(albumId) ?? AlbumKey() } catch ConnectProblem.keychain {
            let value = AlbumKey(ended: true, addresses: try addresses()[albumId] ?? [])
            try write(nil, for: albumId)
            try write(value, for: albumId)
            return value
        }
    }
}

extension AlbumAddress {
    /// The same text for the same place, with the port that a browser leaves out.
    var place: String { "\(url.scheme ?? "")://\(url.host ?? ""):\(url.port ?? (url.scheme == "https" ? 443 : 80))" }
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

    public func addresses() throws -> [String: [String]] {
        var found: CFTypeRef?
        let all: [CFString: Any] = [kSecClass: kSecClassGenericPassword, kSecAttrService: service,
                                    kSecReturnAttributes: true, kSecMatchLimit: kSecMatchLimitAll]
        let status = SecItemCopyMatching(all as CFDictionary, &found)
        if [errSecItemNotFound, errSecNoSuchKeychain, errSecNoDefaultKeychain].contains(status) { return [:] }
        guard status == errSecSuccess, let items = found as? [[CFString: Any]] else { throw ConnectProblem.keychain }
        return Dictionary(items.compactMap { item in
            guard let id = item[kSecAttrAccount] as? String else { return nil }
            return (id, (item[kSecAttrGeneric] as? Data).flatMap { try? JSONDecoder().decode([String].self, from: $0) } ?? [])
        }) { $0 + $1 }
    }

    public func write(_ value: AlbumKey?, for albumId: String) throws {
        guard let value else {
            guard [errSecSuccess, errSecItemNotFound].contains(SecItemDelete(query(albumId) as CFDictionary)) else { throw ConnectProblem.keychain }
            return
        }
        // The addresses stand beside the secret part: macOS shows them without a question.
        let new: [CFString: Any] = [kSecValueData: try JSONEncoder().encode(value), kSecAttrGeneric: try JSONEncoder().encode(value.addresses)]
        var status = SecItemUpdate(query(albumId) as CFDictionary, new as CFDictionary)
        if status == errSecItemNotFound {
            let item = new.merging([kSecAttrSynchronizable: false, kSecAttrLabel: "Our Days"]) { $1 }
            status = SecItemAdd(query(albumId).merging(item) { $1 } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw ConnectProblem.keychain }
    }
}
