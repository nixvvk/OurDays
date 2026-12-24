import AlbumCore
import CoreGraphics
import Foundation
import ImageIO

/// A drawn picture, left half red and right half blue, stored with every detail that a photo can have.
private func drawn(_ width: Int, _ height: Int, turned: Int = 1, date: String? = "2024:05:03 10:00:00", type: String = "public.jpeg") -> Data {
    let page = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.displayP3)!,
                         bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    page.setFillColor(CGColor(srgbRed: 1, green: 0, blue: 0, alpha: 1))
    page.fill(CGRect(x: 0, y: 0, width: width / 2, height: height))
    page.setFillColor(CGColor(srgbRed: 0, green: 0, blue: 1, alpha: 1))
    page.fill(CGRect(x: width / 2, y: 0, width: width - width / 2, height: height))
    let data = NSMutableData(), target = CGImageDestinationCreateWithData(data, type as CFString, 1, nil)!
    var exif: [CFString: Any] = [kCGImagePropertyExifUserComment: "PRIVATE remark", kCGImagePropertyExifLensModel: "PRIVATE lens"]
    exif[kCGImagePropertyExifDateTimeOriginal] = date
    CGImageDestinationAddImage(target, page.makeImage()!, [
        kCGImagePropertyOrientation: turned, kCGImagePropertyExifDictionary: exif,
        kCGImagePropertyTIFFDictionary: [kCGImagePropertyTIFFMake: "PRIVATE maker", kCGImagePropertyTIFFArtist: "PRIVATE artist", kCGImagePropertyTIFFDateTime: "2025:01:01 10:00:00"],
        kCGImagePropertyIPTCDictionary: [kCGImagePropertyIPTCCaptionAbstract: "PRIVATE caption", kCGImagePropertyIPTCKeywords: ["PRIVATE word"]],
        kCGImagePropertyGPSDictionary: [kCGImagePropertyGPSLatitude: 10.5, kCGImagePropertyGPSLatitudeRef: "N", kCGImagePropertyGPSLongitude: 20.5, kCGImagePropertyGPSLongitudeRef: "E"]
    ] as CFDictionary)
    precondition(CGImageDestinationFinalize(target))
    return data as Data
}

private func details(_ file: Data) -> [CFString: Any] {
    CGImageSourceCopyPropertiesAtIndex(CGImageSourceCreateWithData(file as CFData, nil)!, 0, nil) as! [CFString: Any]
}

private func colour(_ file: Data, _ x: Double, _ y: Double) -> [UInt8] {
    let image = CGImageSourceCreateImageAtIndex(CGImageSourceCreateWithData(file as CFData, nil)!, 0, nil)!
    var pixel = [UInt8](repeating: 0, count: 4)
    let page = CGContext(data: &pixel, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                         bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    page.draw(image, in: CGRect(x: -x * Double(image.width), y: -(1 - y) * Double(image.height), width: Double(image.width), height: Double(image.height)))
    return pixel
}

func checkSmallCopy() throws {
    precondition(SmallCopy.isEnough(1024, of: 4032) && SmallCopy.isEnough(700, of: 700) && !SmallCopy.isEnough(360, of: 4032) && !SmallCopy.isEnough(0, of: 0))
    // A drawing without a face is not sent, and neither is a file that is no picture.
    for file in [drawn(900, 700), Data("no picture".utf8)] {
        guard case .nobody = FamilyLook.Picture(file: file) else { preconditionFailure("It would be sent") }
    }
    // Stored lying on its side: the camera was turned. In the copy red has to be above blue.
    let original = drawn(4000, 3000, turned: 6)
    let before = details(original)
    precondition(before[kCGImagePropertyGPSDictionary] != nil && original.range(of: Data("PRIVATE maker".utf8)) != nil, "The drawn photo has no details to lose")
    let copy = SmallCopy.jpeg(SmallCopy.image(from: original)!)!
    let after = details(copy)
    precondition(after[kCGImagePropertyPixelWidth] as? Int == 1200 && after[kCGImagePropertyPixelHeight] as? Int == 1600, "\(after)")
    precondition(after[kCGImagePropertyOrientation] == nil && copy.count <= SmallCopy.bytes)
    let top = colour(copy, 0.5, 0.2), bottom = colour(copy, 0.5, 0.8)
    precondition(top[0] > 200 && top[2] < 60 && bottom[2] > 200 && bottom[0] < 60, "Not upright: \(top) \(bottom)")

    for file in [original, drawn(300, 200), drawn(900, 700, type: "public.png"), drawn(900, 700, type: "public.heic")] {
        let copy = SmallCopy.jpeg(SmallCopy.image(from: file)!)!
        for word in ["PRIVATE", "Exif", "http://ns.adobe.com", "Photoshop", "2024:05", "2025:01"] {
            precondition(copy.range(of: Data(word.utf8)) == nil, "\(word) is in the copy")
        }
        // Before the picture itself there are only the blocks that every JPEG needs.
        var at = 2, marks = Set<UInt8>()
        let bytes = [UInt8](copy)
        while bytes[at + 1] != 0xda { marks.insert(bytes[at + 1]); at += 2 + Int(bytes[at + 2]) << 8 + Int(bytes[at + 3]) }
        precondition(marks.isSubset(of: [0xe0, 0xdb, 0xc0, 0xc2, 0xc4, 0xdd]), "Other blocks: \(marks)")
        for key in [kCGImagePropertyGPSDictionary, kCGImagePropertyTIFFDictionary, kCGImagePropertyIPTCDictionary, kCGImagePropertyMakerAppleDictionary] {
            precondition(details(copy)[key] == nil, "\(key)")
        }
    }
    precondition(details(SmallCopy.jpeg(SmallCopy.image(from: drawn(300, 200))!)!)[kCGImagePropertyPixelWidth] as? Int == 300, "A small photo grew")

    precondition(SmallCopy.hasDate(original) && !SmallCopy.hasDate(drawn(30, 20, date: nil)) && !SmallCopy.hasDate(drawn(30, 20, date: "0000:00:00 00:00:00")))
    precondition(!SmallCopy.hasDate(Data("no picture".utf8)) && SmallCopy.image(from: Data("no picture".utf8)) == nil)
    let face = try SmallCopy.showsFace(SmallCopy.image(from: original)!)
    precondition(!face)
    print("Small copies: upright, small and without any detail of the photo")
}
