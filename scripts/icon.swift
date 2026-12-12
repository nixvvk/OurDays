// Original two-print mark. Generate all sizes locally without an asset download.
import CoreGraphics
import Foundation
import ImageIO

func draw(_ n: Int, to url: URL) {
    let c = CGContext(data: nil, width: n, height: n, bitsPerComponent: 8, bytesPerRow: 0,
                      space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let scale = CGFloat(n) / 1024
    c.scaleBy(x: scale, y: scale)
    func color(_ rgb: Int) -> CGColor {
        CGColor(red: CGFloat(rgb >> 16) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
                blue: CGFloat(rgb & 255) / 255, alpha: 1)
    }
    func rounded(_ rect: CGRect, _ r: CGFloat, _ rgb: Int) {
        c.setFillColor(color(rgb))
        c.addPath(CGPath(roundedRect: rect, cornerWidth: r, cornerHeight: r, transform: nil))
        c.fillPath()
    }
    rounded(CGRect(x: 96, y: 96, width: 832, height: 832), 190, 0x17433D)
    c.translateBy(x: 512, y: 512)
    c.saveGState()
    c.rotate(by: 0.21)
    rounded(CGRect(x: -274, y: -280, width: 445, height: 508), 29, 0xE07647)
    c.restoreGState()
    c.rotate(by: -0.13)
    rounded(CGRect(x: -176, y: -212, width: 448, height: 502), 28, 0xFFFAE9)
    let art = CGRect(x: -139, y: -115, width: 374, height: 364)
    c.clip(to: art)
    c.setFillColor(color(0xBCE1D2)); c.fill(art)
    c.setFillColor(color(0xF9B051))
    c.fillEllipse(in: CGRect(x: 62, y: 86, width: 118, height: 118))
    c.setFillColor(color(0x528F78))
    c.fillEllipse(in: CGRect(x: -390, y: -331, width: 580, height: 398))
    c.setFillColor(color(0x096354))
    c.fillEllipse(in: CGRect(x: -90, y: -353, width: 672, height: 398))
    let out = CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(out, c.makeImage()!, nil)
    precondition(CGImageDestinationFinalize(out))
}
let dir = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16, 32, 128, 256, 512] {
    for multiplier in [1, 2] {
        let suffix = multiplier == 2 ? "@2x" : ""
        draw(size * multiplier, to: dir.appendingPathComponent("icon_\(size)x\(size)\(suffix).png"))
    }
}
