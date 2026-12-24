import XCTest

/// Settings against the mock API (`--mock-api`): pm_demo connects, other tokens are rejected.
@MainActor
final class SettingsUITests: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() async throws {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchArguments = ["--skip-launch-animation", "--mock-api", "--in-memory-store", "--skip-onboarding"]
        app.launch()
    }

    private func openSettings() {
        app.navigationBars["Today"].buttons["toolbar.settings"].tap()  // Today and Courses both have one
        XCTAssertTrue(app.textFields["settings.serverURL"].waitForExistence(timeout: 5))
    }

    private func fill(url: String, token: String) {
        let field = app.textFields["settings.serverURL"]
        field.tap()
        field.typeText(url)
        let tokenField = app.textFields["settings.token"]
        tokenField.tap()
        tokenField.typeText(token)
    }

    private var status: XCUIElement { app.descendants(matching: .any)["settings.status"].firstMatch }

    func testConnectionSucceeds() {
        openSettings()
        fill(url: "https://polymath.example.com", token: "pm_demo")
        app.buttons["settings.test"].tap()
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertTrue(status.label.contains("Connected"), status.label)
        XCTAssertTrue(status.label.contains("Claude"), status.label)
    }

    func testWrongTokenFailsClearly() {
        openSettings()
        fill(url: "https://polymath.example.com", token: "pm_wrong")
        app.buttons["settings.test"].tap()
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertTrue(status.label.contains("rejected this token"), status.label)
    }

    func testUnreachableServerFailsClearly() {
        openSettings()
        fill(url: "https://unreachable.example.com", token: "pm_demo")
        app.buttons["settings.test"].tap()
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertTrue(status.label.contains("refused"), status.label)
    }

    func testInsecureRemoteAddressIsRejectedOnSave() {
        openSettings()
        fill(url: "http://example.com", token: "pm_demo")
        app.buttons["settings.save"].tap()
        XCTAssertTrue(app.alerts["Couldn't save"].waitForExistence(timeout: 5))
    }

    func testConnectLinkFromQRCodeFillsSettings() throws {
        let link = try XCTUnwrap(URL(string: "polymath://connect?server=https%3A%2F%2Fpolymath.example.com&token=pm_demo"))
        app.open(link)
        let field = app.textFields["settings.serverURL"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        XCTAssertEqual(field.value as? String, "https://polymath.example.com")
        app.buttons["settings.test"].tap()
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertTrue(status.label.contains("Connected"), status.label)
    }

    func testConnectLinkDuringOnboardingFillsTheConnectStep() throws {
        app.terminate()
        app.launchArguments = ["--skip-launch-animation", "--mock-api", "--in-memory-store"]
        app.launch()
        XCTAssertTrue(app.buttons["onboarding.skip"].waitForExistence(timeout: 10))
        let link = try XCTUnwrap(URL(string: "polymath://connect?server=https%3A%2F%2Fpolymath.example.com&token=pm_demo"))
        app.open(link)
        let field = app.textFields["onboarding.serverURL"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        XCTAssertEqual(field.value as? String, "https://polymath.example.com")
        app.buttons["onboarding.test"].tap()
        let status = app.descendants(matching: .any)["onboarding.status"].firstMatch
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertTrue(status.label.contains("Connected"), status.label)
    }

    func testAppIconPageListsTheLogoKitIcons() {
        openSettings()
        let row = app.buttons["settings.appIcon"]
        for _ in 0..<5 where !row.isHittable { app.swipeUp() }
        row.tap()
        for icon in ["dark", "pine", "map", "graphite"] {
            XCTAssertTrue(app.buttons["appIcon.\(icon)"].waitForExistence(timeout: 5), icon)
        }
        XCTAssertTrue(app.buttons["appIcon.dark"].isSelected)
    }

    func testAFreshLaunchPlaysTheLogoAnimationAndATapSkipsIt() {
        app.terminate()
        app.launchArguments = ["--mock-api", "--in-memory-store", "--skip-onboarding"]
        app.launch()
        let animation = app.buttons["launchAnimation"]
        XCTAssertTrue(animation.waitForExistence(timeout: 5), "the animation plays on a fresh launch")
        animation.tap()
        let gone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: animation)
        XCTAssertEqual(XCTWaiter().wait(for: [gone], timeout: 5), .completed, "a tap skips it")
        XCUIDevice.shared.press(.home)
        app.activate()
        XCTAssertTrue(app.navigationBars["Today"].waitForExistence(timeout: 10))
        XCTAssertFalse(animation.exists, "no animation when coming back from the background")
    }

    func testSaveKeepsValuesAfterReopening() {
        openSettings()
        fill(url: "Polymath.Example.com/", token: "pm_demo")
        app.buttons["settings.save"].tap()
        // Wait for the sheet to finish closing before tapping the toolbar behind it. (This also fails if iOS
        // shows its "Save Password?" prompt over the app, which the token field must never trigger.)
        let closed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"),
                                               object: app.navigationBars["Today"].buttons["toolbar.settings"])
        XCTAssertEqual(XCTWaiter().wait(for: [closed], timeout: 10), .completed)
        openSettings()
        XCTAssertEqual(app.textFields["settings.serverURL"].value as? String, "https://polymath.example.com")
    }
}
