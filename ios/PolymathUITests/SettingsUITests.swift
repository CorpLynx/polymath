import XCTest

/// Settings against the mock API (`--mock-api`): pm_demo connects, other tokens are rejected.
final class SettingsUITests: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchArguments = ["--mock-api"]
        app.launch()
    }

    private func openSettings() {
        app.buttons["toolbar.settings"].firstMatch.tap()
        XCTAssertTrue(app.textFields["settings.serverURL"].waitForExistence(timeout: 5))
    }

    private func fill(url: String, token: String) {
        let field = app.textFields["settings.serverURL"]
        field.tap()
        field.typeText(url)
        let tokenField = app.secureTextFields["settings.token"]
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

    func testSaveKeepsValuesAfterReopening() {
        openSettings()
        fill(url: "Polymath.Example.com/", token: "pm_demo")
        app.buttons["settings.save"].tap()
        XCTAssertTrue(app.buttons["toolbar.settings"].firstMatch.waitForExistence(timeout: 5))
        openSettings()
        XCTAssertEqual(app.textFields["settings.serverURL"].value as? String, "https://polymath.example.com")
    }
}
