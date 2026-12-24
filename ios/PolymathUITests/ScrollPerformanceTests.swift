import XCTest

/// Scroll hitches on a real course page, measured on a device with the learner's own courses (the simulator
/// doesn't render like a phone, so it's skipped there and in CI). Reports the hitch time ratio: milliseconds of
/// late frames per second of scrolling (Apple counts under 5 as good, over 10 as bad).
///   xcodebuild test ... -destination id=<device> -only-testing:PolymathUITests/ScrollPerformanceTests
@MainActor
final class ScrollPerformanceTests: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() async throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Scroll performance is measured on a device.")
        #else
        continueAfterFailure = false
        app = XCUIApplication()
        #endif
    }

    private func launch(_ extra: [String] = []) {
        app.launchArguments = ["--skip-launch-animation", "--skip-onboarding"] + extra
        app.launch()
    }

    /// A course from the grid: PERF_COURSE if set (pass TEST_RUNNER_PERF_COURSE=<title> to xcodebuild), otherwise the
    /// first one that isn't the small bundled sample.
    private func openCourse() throws {
        app.tabBars.buttons["Courses"].tap()
        let cards = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'course.card.'"))
        guard cards.firstMatch.waitForExistence(timeout: 10) else { throw XCTSkip("No courses on this device.") }
        if let title = ProcessInfo.processInfo.environment["PERF_COURSE"] {
            app.buttons["course.card.\(title)"].tap()
        } else {
            let real = app.buttons.matching(NSPredicate(
                format: "identifier BEGINSWITH 'course.card.' AND identifier != 'course.card.Intro Chemistry'"))
            (real.firstMatch.waitForExistence(timeout: 10) ? real.firstMatch : cards.firstMatch).tap()
        }
        XCTAssertTrue(app.buttons["module.1"].waitForExistence(timeout: 10))
    }

    /// Expands every module on the path. The path is lazy, so a module further down only exists once it has
    /// scrolled near the screen.
    private func expandAllModules() {
        for order in 2..<30 {
            let module = app.buttons["module.\(order)"]
            for _ in 0..<6 where !(module.exists && module.isHittable) { app.swipeUp(velocity: .slow) }
            guard module.exists, module.isHittable else { break }
            module.tap()
        }
        scrollToTop()
    }

    /// Back to the top. A swipe down that starts at the top closes the page (the grid's zoom transition), so this
    /// stops as soon as the segment picker is on screen.
    private func scrollToTop() {
        let picker = app.segmentedControls["course.segment"]
        for _ in 0..<30 where !(picker.exists && picker.isHittable) { app.swipeDown(velocity: .fast) }
    }

    /// Three fast flings down the page and two back, five times, measured from the top each time.
    private func measureScrolling() {
        let picker = app.segmentedControls["course.segment"]
        let options = XCTMeasureOptions()
        options.iterationCount = 5
        options.invocationOptions = [.manuallyStart, .manuallyStop]
        measure(metrics: [XCTOSSignpostMetric.scrollDecelerationMetric, XCTOSSignpostMetric.scrollDraggingMetric],
                options: options) {
            startMeasuring()
            for _ in 0..<3 { app.swipeUp(velocity: .fast) }
            for _ in 0..<2 where !(picker.exists && picker.isHittable) { app.swipeDown(velocity: .fast) }
            stopMeasuring()
            scrollToTop()
        }
    }

    func testScrollingTheCoursePath() throws {
        launch()
        try openCourse()
        expandAllModules()
        measureScrolling()
    }

    /// The first lesson of a course package copied to Documents/Import just before the run, read into an in-memory
    /// store, so flinging to the end doesn't complete a lesson in the learner's own courses:
    ///   xcrun devicectl device copy to --device <id> --domain-type appDataContainer \
    ///     --domain-identifier com.corplynx.polymath --source course.json --destination Documents/Import/course.json
    func testScrollingALesson() throws {
        launch(["--in-memory-store"])
        try openCourse()
        app.buttons["course.continue"].tap()
        let web = app.webViews.firstMatch
        XCTAssertTrue(web.waitForExistence(timeout: 30))
        XCTAssertTrue(web.staticTexts.firstMatch.waitForExistence(timeout: 30))
        let options = XCTMeasureOptions()
        options.iterationCount = 5
        measure(metrics: [XCTOSSignpostMetric.scrollDecelerationMetric, XCTOSSignpostMetric.scrollDraggingMetric],
                options: options) {
            // Fast flings through the lesson and back, where the lag showed.
            for _ in 0..<6 { web.swipeUp(velocity: .fast) }
            for _ in 0..<6 { web.swipeDown(velocity: .fast) }
        }
    }

    func testScrollingTheCourseCards() throws {
        launch()
        try openCourse()
        app.segmentedControls["course.segment"].buttons["Cards"].tap()
        measureScrolling()
    }
}
