import AlbumCore
import Foundation
import CryptoKit

func checkFingerprints() throws {
    struct Sample: Decodable {
        let width, height, seed: Int
        let hash, pixels, rgbDigest, horizontalHash, horizontalRGB: String
        let ratio: Double
    }
    let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("album/fixtures/fingerprints.json")
    let samples = try JSONDecoder().decode([Sample].self, from: Data(contentsOf: file))
    for sample in samples {
        var bytes = [UInt8]()
        for i in 0..<(sample.width * sample.height * 3) {
            let v = i * sample.seed + (i / 9) * 11 + i * i / 31
            bytes.append(UInt8(truncatingIfNeeded: v))
        }
        for order in [PictureFingerprint.ResizeOrder.adaptive, .horizontalFirst] {
            guard let fp = PictureFingerprint(width: sample.width, height: sample.height,
                                             bytes: bytes, order: order) else {
                preconditionFailure("Missing fingerprint")
            }
            let rgb = SHA256.hash(data: Data(fp.rgb)).map { String(format: "%02x", $0) }.joined()
            precondition(fp.pixels == sample.pixels && fp.ratio == sample.ratio)
            precondition(fp.hash == (order == .adaptive ? sample.hash : sample.horizontalHash))
            precondition(rgb == (order == .adaptive ? sample.rgbDigest : sample.horizontalRGB))
        }
    }
    precondition(PictureFingerprint(width: 0, height: 1, bytes: [], order: .adaptive) == nil)
    print("Shared RGB fingerprint table passed")
}
