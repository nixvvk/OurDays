// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "OurDays",
    platforms: [.macOS(.v14)],
    products: [.executable(name: "OurDays", targets: ["OurDays"])],
    targets: [
        .target(name: "AlbumCore"),
        .executableTarget(name: "OurDays", dependencies: ["AlbumCore"]),
        .executableTarget(name: "WeekendChecks", dependencies: ["AlbumCore"]),
        .executableTarget(name: "ResumeChecks", dependencies: ["AlbumCore"]),
        .executableTarget(name: "VideoJourney", dependencies: ["AlbumCore"]),
        .executableTarget(name: "ConnectJourney", dependencies: ["AlbumCore"]),
        .executableTarget(name: "ImportChecks", dependencies: ["AlbumCore"])
    ]
)
