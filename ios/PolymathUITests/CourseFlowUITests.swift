import XCTest

/// M1 flows against the bundled sample course, with the mock API.
@MainActor
final class CourseFlowUITests: XCTestCase {
    /// The first WKWebView launch is slow on CI simulators.
    private let webTimeout: TimeInterval = 30
    override func setUp() async throws {
        continueAfterFailure = false
    }

    private func launch(_ extra: [String] = [], appearance: String? = nil) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["--skip-launch-animation", "--mock-api"] + extra
        if let appearance { app.launchArguments += ["--appearance", appearance] }
        app.launch()
        return app
    }

    private func snapshot(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func openSampleCourse(_ app: XCUIApplication) {
        app.tabBars.buttons["Courses"].tap()
        let card = app.buttons["course.card.Intro Chemistry"]
        XCTAssertTrue(card.waitForExistence(timeout: 10))
        card.tap()
        XCTAssertTrue(app.buttons["course.continue"].waitForExistence(timeout: 5))
    }

    func testFirstLaunchOnboardingEndsInTheSampleCourse() {
        let app = launch(["--in-memory-store"])
        XCTAssertTrue(app.buttons["onboarding.next"].waitForExistence(timeout: 10))
        snapshot(app, "onboarding-welcome")
        app.buttons["onboarding.skip"].tap()

        XCTAssertTrue(app.buttons["onboarding.serverLater"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["onboarding.serverContinue"].isEnabled, "Continue needs a tested connection")
        app.buttons["onboarding.serverLater"].tap()

        let reminder = app.switches["onboarding.reminder"]
        XCTAssertTrue(reminder.waitForExistence(timeout: 5))
        reminder.switches.firstMatch.tap()  // no reminder, so no permission prompt in the test
        app.buttons["onboarding.goalContinue"].tap()

        XCTAssertTrue(app.buttons["onboarding.sample"].waitForExistence(timeout: 5))
        snapshot(app, "onboarding-start")
        app.buttons["onboarding.sample"].tap()
        XCTAssertTrue(app.buttons["course.continue"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Atoms and the periodic table"].exists)
    }

    func testCoursesGridAndCoursePage() {
        let app = launch(["--in-memory-store", "--skip-onboarding"])
        app.tabBars.buttons["Courses"].tap()
        let card = app.buttons["course.card.Intro Chemistry"]
        XCTAssertTrue(card.waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["Next: What matter is made of"].exists)
        XCTAssertTrue(app.buttons["course.resume"].exists)
        snapshot(app, "courses-grid")

        card.tap()
        XCTAssertTrue(app.buttons["course.continue"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["lesson.row.What matter is made of"].exists)
        snapshot(app, "course-path")

        app.segmentedControls["course.segment"].buttons["Library"].tap()
        XCTAssertTrue(app.staticTexts["Core text"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Chemistry 2e"].exists)
        snapshot(app, "course-library")

        app.segmentedControls["course.segment"].buttons["Cards"].tap()
        XCTAssertTrue(app.staticTexts["62 cards"].waitForExistence(timeout: 5))
    }

    func testCourseContextMenuPausesAndArchives() {
        let app = launch(["--in-memory-store", "--skip-onboarding"])
        app.tabBars.buttons["Courses"].tap()
        let card = app.buttons["course.card.Intro Chemistry"]
        XCTAssertTrue(card.waitForExistence(timeout: 10))
        card.press(forDuration: 1.0)
        app.buttons["Pause"].tap()
        XCTAssertTrue(app.staticTexts["Paused"].waitForExistence(timeout: 5))
        card.press(forDuration: 1.0)
        app.buttons["Archive"].tap()
        XCTAssertTrue(app.staticTexts["Archived"].waitForExistence(timeout: 5))
        card.press(forDuration: 1.0)
        app.buttons["Delete…"].tap()
        XCTAssertTrue(app.buttons["Delete course"].waitForExistence(timeout: 5), "delete asks for confirmation")
        app.buttons["Delete course"].tap()
        XCTAssertTrue(app.staticTexts["No courses yet"].waitForExistence(timeout: 5))
    }

    /// A lesson renders offline, saves its position and comes back to it after the app is relaunched.
    func testLessonRendersSavesPositionAndResumesAfterRelaunch() {
        var app = launch(["--reset-data", "--skip-onboarding"])
        openSampleCourse(app)
        app.buttons["course.continue"].tap()

        let web = app.webViews.firstMatch
        XCTAssertTrue(web.waitForExistence(timeout: webTimeout))
        XCTAssertTrue(web.staticTexts["Matter is anything with mass"].waitForExistence(timeout: webTimeout), "lesson text rendered")
        snapshot(app, "lesson-top")
        for _ in 0..<4 { web.swipeUp(velocity: .fast) }
        sleep(3)  // positions save at most every 2 seconds
        snapshot(app, "lesson-scrolled")
        let progress = app.progressIndicators["Lesson progress"]
        XCTAssertNotEqual(progress.value as? String, "0 percent")
        let saved = progress.value as? String

        app.terminate()
        app = launch(["--skip-onboarding"])
        app.tabBars.buttons["Courses"].tap()
        let resume = app.buttons["course.resume"]
        XCTAssertTrue(resume.waitForExistence(timeout: 10))
        resume.tap()
        let web2 = app.webViews.firstMatch
        XCTAssertTrue(web2.waitForExistence(timeout: webTimeout))
        // Wait until the lesson has rendered (the page stays hidden until then).
        let rendered = XCTNSPredicateExpectation(predicate: NSPredicate(format: "count > 3"), object: web2.staticTexts)
        XCTAssertEqual(XCTWaiter().wait(for: [rendered], timeout: webTimeout), .completed)
        XCTAssertEqual(app.progressIndicators["Lesson progress"].value as? String, saved)
        // Restored partway down: the first section's heading is above the visible area (or out of the tree).
        let heading = web2.staticTexts["Matter is anything with mass"]
        let restored = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            !heading.exists || heading.frame.maxY < web2.frame.minY + 1
        }, object: nil)
        XCTAssertEqual(XCTWaiter().wait(for: [restored], timeout: 10), .completed, "position restored")
        snapshot(app, "lesson-resumed")
    }

    func testMarkCompleteMovesToTheNextLesson() {
        let app = launch(["--in-memory-store", "--skip-onboarding"])
        openSampleCourse(app)
        app.buttons["course.continue"].tap()
        XCTAssertTrue(app.buttons["lesson.markComplete"].waitForExistence(timeout: 10))
        app.buttons["lesson.markComplete"].tap()
        XCTAssertTrue(app.buttons["lesson.completed"].waitForExistence(timeout: 5))
        app.buttons["lesson.next"].tap()
        XCTAssertTrue(app.webViews.firstMatch.staticTexts["Inside the atom"].waitForExistence(timeout: webTimeout))
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.buttons["course.continue"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["course.continue"].label.contains("Atomic structure and isotopes"))
    }

    func testInlineCheckGivesFeedback() {
        let app = launch(["--in-memory-store", "--skip-onboarding"])
        openSampleCourse(app)
        app.buttons["course.continue"].tap()
        let web = app.webViews.firstMatch
        XCTAssertTrue(web.staticTexts["Matter is anything with mass"].waitForExistence(timeout: webTimeout))
        let option = web.buttons["A homogeneous mixture"].firstMatch
        var swipes = 0
        while !(option.exists && option.isHittable && option.frame.maxY < app.progressIndicators["Lesson progress"].frame.minY - 20),
              swipes < 12 {
            web.swipeUp(velocity: .slow)
            swipes += 1
        }
        XCTAssertTrue(option.isHittable)
        option.tap()
        XCTAssertTrue(web.staticTexts["Correct"].waitForExistence(timeout: 5))
        snapshot(app, "lesson-check-answered")
    }

    func testVideoBlockOpensThePlayerAndCitationOpensTheSource() {
        let app = launch(["--in-memory-store", "--skip-onboarding"])
        openSampleCourse(app)
        app.buttons["lesson.row.Why the periodic table is shaped that way"].tap()
        let web = app.webViews.firstMatch
        let video = web.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Play video'")).firstMatch
        XCTAssertTrue(video.waitForExistence(timeout: webTimeout))
        video.tap()
        XCTAssertTrue(app.navigationBars["Video"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Plays 0:00–11:21"].exists)
        snapshot(app, "video-sheet")
        app.buttons["Done"].tap()

        let cite = web.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Source: Chemistry 2e'")).firstMatch
        var swipes = 0
        while !cite.isHittable && swipes < 8 { web.swipeUp(velocity: .slow); swipes += 1 }
        cite.tap()
        XCTAssertTrue(app.navigationBars["Source"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Open §2.5"].exists)
    }

    func testDarkModeMathLesson() {
        let app = launch(["--in-memory-store", "--skip-onboarding"], appearance: "dark")
        openSampleCourse(app)
        app.buttons["lesson.row.Atomic structure and isotopes"].tap()
        XCTAssertTrue(app.webViews.firstMatch.staticTexts["Average atomic mass"].waitForExistence(timeout: webTimeout))
        snapshot(app, "lesson-math-dark-top")
        for _ in 0..<3 { app.webViews.firstMatch.swipeUp(velocity: .slow) }
        snapshot(app, "lesson-math-dark")
    }
}
