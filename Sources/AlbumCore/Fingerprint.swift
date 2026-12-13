import CryptoKit
import Foundation

/// A match candidate for an upright, packed RGB8 image. No library metadata.
/// The album must still use capture time and reject ambiguous matches.
public struct PictureFingerprint: Equatable, Sendable {
    public let hash: String
    public let rgb: [UInt8]
    public let ratio: Double
    public let pixels: String

    /// The linking contract must specify the server's resizing convention.
    /// Never pick the order that happens to produce the closest match.
    public enum ResizeOrder: Sendable { case horizontalFirst, adaptive }

    public init?(width: Int, height: Int, bytes: [UInt8], order: ResizeOrder) {
        guard width > 0, height > 0, width <= 65536, height <= 65536,
              width * height <= 60_000_000, bytes.count == width * height * 3 else { return nil }
        ratio = Double(width) / Double(height)
        var digest = SHA256()
        digest.update(data: Data("(\(width), \(height))".utf8))
        bytes.withUnsafeBytes { digest.update(bufferPointer: $0) }
        pixels = digest.finalize().map { String(format: "%02x", $0) }.joined()
        rgb = Self.resize(bytes, width, height, 16, 16, order)
        let small = Self.resize(bytes, width, height, 9, 8, order)
        func gray(_ i: Int) -> Int {
            let start = i * 3
            let red = 19595 * Int(small[start])
            let green = 38470 * Int(small[start + 1])
            let blue = 7471 * Int(small[start + 2])
            return (red + green + blue + 32768) >> 16
        }
        var bits: UInt64 = 0
        for y in 0..<8 {
            for x in 0..<8 {
                let i = y * 9 + x
                bits = (bits << 1) | (gray(i) > gray(i + 1) ? 1 : 0)
            }
        }
        hash = String(format: "%016llx", bits)
    }

    // Match the server's separable bicubic interpolation, including rounding
    // and clipping after each axis. A system thumbnail uses different kernels.
    private static func taps(_ source: Int, _ dest: Int) -> [[(Int, Int)]] {
        let scale = Double(source) / Double(dest), spread = max(scale, 1)
        return (0..<dest).map { j in
            let x = (Double(j) + 0.5) * scale
            var weights = [(Int, Double)]()
            var sum = 0.0
            let lo = max(Int(x - 2 * spread + 0.5), 0)
            let hi = min(Int(x + 2 * spread + 0.5), source)
            for i in lo..<hi {
                let u = abs((Double(i) - x + 0.5) * (1.0 / spread))
                let w: Double
                if u < 1 { w = ((1.5 * u - 2.5) * u) * u + 1 }
                else if u < 2 { w = (((u - 5) * u + 8) * u - 4) * (-0.5) }
                else { continue }
                sum += w
                weights.append((i, w))
            }
            return weights.map { ($0.0, Int(($0.1 / sum * 4194304).rounded())) }
        }
    }

    private static func resize(_ input: [UInt8], _ w: Int, _ h: Int, _ dw: Int, _ dh: Int, _ order: ResizeOrder) -> [UInt8] {
        // For tall reductions the album's image library rounds the vertical
        // samples first. The order matters at low contrast.
        if order == .adaptive && h > dh && h - dh > 2 * (w - dw) {
            return pass(pass(input, w, h, w, dh), w, dh, dw, dh)
        }
        return pass(input, w, h, dw, dh)
    }

    private static func pass(_ input: [UInt8], _ w: Int, _ h: Int, _ dw: Int, _ dh: Int) -> [UInt8] {
        let temp: [UInt8]
        if w == dw {
            temp = input
        } else {
            let xs = taps(w, dw)
            var buffer = [UInt8](repeating: 0, count: dw * h * 3)
            for y in 0..<h {
                for x in 0..<dw {
                    for c in 0..<3 {
                        var acc = 1 << 21
                        for (i, weight) in xs[x] { acc += weight * Int(input[(y*w+i)*3+c]) }
                        buffer[(y*dw+x)*3+c] = UInt8(clamping: acc >> 22)
                    }
                }
            }
            temp = buffer
        }
        if h == dh { return temp }
        let ys = taps(h, dh)
        var result = [UInt8](repeating: 0, count: dw * dh * 3)
        for y in 0..<dh {
            for i in 0..<(dw * 3) {
                var acc = 1 << 21
                for (j, weight) in ys[y] { acc += weight * Int(temp[j*dw*3+i]) }
                result[y*dw*3+i] = UInt8(clamping: acc >> 22)
            }
        }
        return result
    }
}
