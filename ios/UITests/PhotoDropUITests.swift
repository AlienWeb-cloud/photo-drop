import XCTest

/// Drives the real app (and the Photos app's share sheet) in the simulator against a real
/// Photo Drop server. CI passes the server link as TEST_RUNNER_PHOTODROP_LINK.
final class PhotoDropUITests: XCTestCase {
    private var link: String!

    override func setUpWithError() throws {
        continueAfterFailure = false
        guard let l = ProcessInfo.processInfo.environment["PHOTODROP_LINK"], !l.isEmpty else {
            throw XCTSkip("PHOTODROP_LINK not set: no server to talk to")
        }
        link = l
    }

    private func centre(_ e: XCUIElement) -> XCUICoordinate {
        e.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
    }

    private func shot(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }

    /// The app itself (its own Info.plist, app group, plain http to the computer) connects.
    func test1AppConnects() throws {
        let app = XCUIApplication()
        app.launchArguments = ["-dropLink", link]
        app.launch()
        XCTAssertTrue(app.staticTexts["Connected"].waitForExistence(timeout: 20), "app never showed Connected")
        XCTAssertTrue(app.buttons["Choose photos and videos"].exists)
        shot("app-connected")
    }

    /// Photos → Share → Photo Drop sends the photo (CI then checks it landed on the computer).
    func test2ShareFromPhotos() throws {
        // The link must be saved by the app first; the extension reads it from the app group.
        let app = XCUIApplication()
        app.launchArguments = ["-dropLink", link]
        app.launch()
        XCTAssertTrue(app.staticTexts["Connected"].waitForExistence(timeout: 20))
        app.terminate()

        let photos = XCUIApplication(bundleIdentifier: "com.apple.mobileslideshow")
        photos.launch()
        // First-run sheets in Photos ("What's New", "Continue"); they can come one after another.
        // Keep going until no such button is left (it may still be animating in, so tap its centre).
        let grid = photos.images.matching(identifier: "PXGGridLayout-Info")
        var clear = 0
        // System alerts (Photos asking to send notifications) belong to SpringBoard, not Photos.
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        for _ in 0..<12 where clear < 2 {
            let candidates = ["Continue", "Not Now", "OK"].map { photos.buttons[$0] }
                + ["Don\u{2019}t Allow", "Don't Allow"].map { springboard.buttons[$0] }
            if let b = candidates.first(where: { $0.waitForExistence(timeout: 1) }) {
                b.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
                clear = 0
                sleep(1)
            } else {
                clear += 1
            }
        }
        // Grid thumbnails are labelled "Photo, <date>"; the newest (the one CI added) is last.
        XCTAssertTrue(grid.firstMatch.waitForExistence(timeout: 20), "no photo grid in Photos")
        let newest = grid.element(boundBy: grid.count - 1)
        shot("photos-grid")
        // Photos' grid thumbnails report "not hittable" even when on screen: tap where they are.
        centre(newest).tap()
        let share = photos.buttons["Share"]
        XCTAssertTrue(share.waitForExistence(timeout: 10), "no Share button")
        centre(share).tap()
        shot("share-sheet")

        // Our extension in the share sheet's app row (scroll the row if needed).
        let target = photos.collectionViews.cells.matching(NSPredicate(format: "label CONTAINS 'Photo Drop'")).firstMatch
        var tries = 0
        while !target.waitForExistence(timeout: 3) && tries < 4 {
            photos.collectionViews.firstMatch.swipeLeft()
            tries += 1
        }
        XCTAssertTrue(target.exists, "Photo Drop is not in the share sheet")
        centre(target).tap()
        sleep(3)
        shot("share-opened")
        XCTAssertFalse(photos.staticTexts.containing(NSPredicate(format: "label BEGINSWITH 'Open the Photo Drop app once'")).firstMatch.exists,
                       "the Share extension cannot see the link the app saved (app group)")

        // The extension shows the item, sends it and closes by itself.
        let sent = photos.staticTexts["All sent to your computer."]
        let gone = NSPredicate(format: "exists == false")
        if sent.waitForExistence(timeout: 30) { shot("share-sent") }
        expectation(for: gone, evaluatedWith: photos.navigationBars["Photo Drop"])
        waitForExpectations(timeout: 30)
    }
}
