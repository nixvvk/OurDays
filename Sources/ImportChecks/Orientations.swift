import AlbumCore
import Foundation

func checkOrientations() throws {
    struct Table: Decodable {
        struct Item: Decodable {
            let exif, width, height, column, row: Int
        }
        let width, height, column, row: Int
        let upright: [Item]
    }
    let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("album/fixtures/orientations.json")
    let table = try JSONDecoder().decode(Table.self, from: Data(contentsOf: file))
    precondition(table.upright.map(\.exif).sorted() == Array(1...8))
    // Use the centre of each pixel, so the two origins agree at the edges too.
    let x = (Double(table.column) + 0.5) / Double(table.width)
    let y = (Double(table.row) + 0.5) / Double(table.height)
    for item in table.upright {
        guard let point = UprightPosition(pixelX: x, pixelY: y, size: 0.25, exif: item.exif)
        else { preconditionFailure("Missing orientation") }
        precondition(abs(point.x * Double(item.width) - Double(item.column) - 0.5) < 1e-10)
        precondition(abs(point.y * Double(item.height) - Double(item.row) - 0.5) < 1e-10)
        precondition(point.size == 0.25)
    }
    for code in [0, 9] {
        precondition(UprightPosition(pixelX: x, pixelY: y, size: 0.25, exif: code) == nil)
    }
    precondition(UprightPosition(pixelX: .nan, pixelY: y, size: 0.25, exif: 1) == nil)
    precondition(UprightPosition(pixelX: x, pixelY: y, size: 0, exif: 1) == nil)
    print("All eight shared orientation markers passed")
}
