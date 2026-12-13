/// Fractional centre from the top left of an upright photo. The diameter
/// stays relative to the longer side, even when width and height swap.
public struct UprightPosition: Equatable, Sendable {
    public let x, y, size: Double

    /// A mark in the stored pixels, measured from the top left, before EXIF.
    /// Never apply this to an already oriented Photos observation.
    public init?(pixelX x: Double, pixelY y: Double, size: Double, exif: Int) {
        guard (0...1).contains(x), (0...1).contains(y), size > 0, size <= 1 else { return nil }
        self.size = size
        switch exif {
        case 1: (self.x, self.y) = (x, y)
        case 2: (self.x, self.y) = (1 - x, y)
        case 3: (self.x, self.y) = (1 - x, 1 - y)
        case 4: (self.x, self.y) = (x, 1 - y)
        case 5: (self.x, self.y) = (y, x)
        case 6: (self.x, self.y) = (1 - y, x)
        case 7: (self.x, self.y) = (1 - y, 1 - x)
        case 8: (self.x, self.y) = (y, 1 - x)
        default: return nil
        }
    }

    /// The Photos index uses a lower-left origin on the upright image.
    /// Only unadjusted assets are eligible. Do not apply EXIF a second time.
    public init(photos region: PeopleIndex.Region) {
        x = region.x
        y = 1 - region.y
        size = region.size
    }
}
