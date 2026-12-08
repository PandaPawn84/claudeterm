// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "ClaudetermApp",
    platforms: [.macOS(.v13)],
    dependencies: [
        // Pinned: last SwiftTerm release that builds with Swift 5.9 toolchains (Xcode 15+).
        .package(url: "https://github.com/migueldeicaza/SwiftTerm.git", exact: "1.17.0"),
    ],
    targets: [
        .executableTarget(
            name: "ClaudetermApp",
            dependencies: [.product(name: "SwiftTerm", package: "SwiftTerm")],
            path: "Sources/ClaudetermApp"
        ),
    ]
)
