import UIKit
import UniformTypeIdentifiers
import XCTest

/// Unit checks, plus a live round trip against a real Photo Drop server when
/// PHOTODROP_LINK is set (CI starts server.py and passes its link).
final class DropClientTests: XCTestCase {

    func testNormaliseAcceptsWhatTheComputerShows() {
        let want = "http://192.168.3.250:8790/NayMxNAIZxrI/"
        XCTAssertEqual(DropConfig.normalise("http://192.168.3.250:8790/NayMxNAIZxrI/")?.absoluteString, want)
        XCTAssertEqual(DropConfig.normalise("  http://192.168.3.250:8790/NayMxNAIZxrI  ")?.absoluteString, want)
        XCTAssertEqual(DropConfig.normalise("Open on your phone: http://192.168.3.250:8790/NayMxNAIZxrI/ping?x=1#y")?.absoluteString, want)
        XCTAssertNil(DropConfig.normalise("http://192.168.3.250:8790/"), "a link with no key is refused")
        XCTAssertNil(DropConfig.normalise("ftp://192.168.3.250/abc/"))
        XCTAssertNil(DropConfig.normalise("hello"))
    }

    func testUploadNameKeepsOriginalAndRefusesOthers() {
        XCTAssertEqual(DropFiles.uploadName(original: "IMG_0001.HEIC", type: nil), "IMG_0001.heic")
        XCTAssertEqual(DropFiles.uploadName(original: "clip.MOV", type: .quickTimeMovie), "clip.mov")
        XCTAssertEqual(DropFiles.uploadName(original: "IMG_0002", type: .jpeg), "IMG_0002.jpeg")
        XCTAssertEqual(DropFiles.uploadName(original: nil, type: .png), "photo.png")
        XCTAssertNil(DropFiles.uploadName(original: "notes.pdf", type: .pdf))
    }

    func testShareNamePrefersTheSharingAppsName() {
        let generic = URL(fileURLWithPath: "/tmp/x/JPEG image.jpeg")
        XCTAssertEqual(DropFiles.shareName(suggested: "IMG_2865", file: generic, type: .jpeg), "IMG_2865.jpeg")
        XCTAssertEqual(DropFiles.shareName(suggested: "IMG_2865.HEIC", file: URL(fileURLWithPath: "/tmp/x/a.heic"), type: .heic), "IMG_2865.heic")
        XCTAssertEqual(DropFiles.shareName(suggested: "ci-share-sheet", file: URL(fileURLWithPath: "/tmp/x/b.jpg"), type: .jpeg), "ci-share-sheet.jpg")
        XCTAssertEqual(DropFiles.shareName(suggested: "Screenshot at 3.04.05 pm", file: URL(fileURLWithPath: "/tmp/x/c.png"), type: .png), "Screenshot at 3.04.05 pm.png")
        XCTAssertEqual(DropFiles.shareName(suggested: nil, file: URL(fileURLWithPath: "/tmp/x/IMG_1.MOV"), type: .quickTimeMovie), "IMG_1.mov")
        XCTAssertNil(DropFiles.shareName(suggested: "notes", file: URL(fileURLWithPath: "/tmp/x/n.pdf"), type: .pdf))
    }

    // MARK: live round trip

    private func liveLink() throws -> URL {
        guard let raw = ProcessInfo.processInfo.environment["PHOTODROP_LINK"], let url = DropConfig.normalise(raw) else {
            throw XCTSkip("PHOTODROP_LINK not set: no server to talk to")
        }
        return url
    }

    /// A small real JPEG.
    private func jpegFile(named name: String) throws -> URL {
        let size = CGSize(width: 64, height: 48)
        let image = UIGraphicsImageRenderer(size: size).image { ctx in
            UIColor.systemBlue.setFill()
            ctx.fill(CGRect(origin: .zero, size: size))
        }
        let url = try ItemLoader.tempFolder().appendingPathComponent(name)
        try XCTUnwrap(image.jpegData(compressionQuality: 0.9)).write(to: url)
        return url
    }

    func testLivePingAndUpload() async throws {
        let client = DropClient(base: try liveLink())
        let version = try await client.ping()
        XCTAssertTrue(version.hasPrefix("photodrop"), version)

        var seen: [Double] = []
        let saved = try await client.upload(file: try jpegFile(named: "ci-iphone-app.jpg"), name: "ci-iphone-app.jpg") { seen.append($0) }
        XCTAssertTrue(saved.hasSuffix("ci-iphone-app.jpg"), saved)
        XCTAssertEqual(seen.last, 1)
    }

    func testLiveShareSheetPath() async throws {
        let link = try liveLink()
        // The Share extension gets an NSItemProvider; this is the same path.
        let provider = try XCTUnwrap(NSItemProvider(contentsOf: try jpegFile(named: "ci-share-sheet.jpg")))
        // Photos sets the item's name ("IMG_2865"); a bare file provider does not (run 4 sent
        // "JPEG image.jpeg"). Set it the way Photos does.
        provider.suggestedName = "ci-share-sheet"
        let file = try await ItemLoader.load(provider)
        // The sharing app's name is kept; iOS may hand the JPEG over as .jpeg or .jpg.
        XCTAssertTrue(["ci-share-sheet.jpg", "ci-share-sheet.jpeg"].contains(file.name), file.name)
        let saved = try await DropClient(base: link).upload(file: file.url, name: file.name) { _ in }
        XCTAssertTrue(saved.hasSuffix(file.name), saved)
    }

    func testLiveRefusesNonPhoto() async throws {
        let client = DropClient(base: try liveLink())
        let url = try ItemLoader.tempFolder().appendingPathComponent("fake.jpg")
        try Data("MZ this is not a photo".utf8).write(to: url)
        do {
            _ = try await client.upload(file: url, name: "fake.jpg") { _ in }
            XCTFail("server accepted a file that is not a photo")
        } catch let e as DropError {
            XCTAssertTrue(e.message.contains("not a photo"), e.message)
        }
    }

    func testLiveWrongKeyIsRefused() async throws {
        let link = try liveLink()
        let wrong = URL(string: "http://\(link.host!):\(link.port!)/wrongkey/")!
        do {
            _ = try await DropClient(base: wrong).ping()
            XCTFail("a wrong key was accepted")
        } catch let e as DropError {
            XCTAssertTrue(e.message.contains("does not open Photo Drop"), e.message)
        }
    }
}
