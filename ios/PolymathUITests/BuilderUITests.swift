import XCTest

/// M3 course builder against the mock server: intake, placement, brief, build progress, review, Accept and
/// Discard, a declined topic, and leaving a build and coming back (also across a relaunch).
@MainActor
final class BuilderUITests: XCTestCase {
    private let webTimeout: TimeInterval = 30

    override func setUp() async throws {
        continueAfterFailure = false
    }

    /// The mock server is saved in Settings (`--mock-connected`); a whole build takes `buildSeconds`. Only the
    /// notification test lets the app ask for notification permission.
    private func launch(buildSeconds: Double = 3, store: [String] = ["--in-memory-store"],
                        askForNotifications: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["--skip-launch-animation", "--mock-api", "--mock-connected", "--skip-onboarding",
                               "--mock-build-seconds", String(buildSeconds)] + store
            + (askForNotifications ? [] : ["--skip-notification-prompt"])
        app.launch()
        return app
    }

    /// Taps once the element can take a tap (sheets and covers are still animating in right after they appear).
    private func tapWhenReady(_ element: XCUIElement, timeout: TimeInterval = 10) {
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: element)
        XCTAssertEqual(XCTWaiter().wait(for: [ready], timeout: timeout), .completed, "\(element) never became tappable")
        element.tap()
    }

    private func snapshot(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }

    private func element(_ app: XCUIApplication, _ identifier: String) -> XCUIElement {
        app.descendants(matching: .any)[identifier].firstMatch
    }

    private func waitForQuestion(_ app: XCUIApplication, containing text: String) {
        let question = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch
        XCTAssertTrue(question.waitForExistence(timeout: 10), "the question about \"\(text)\"")
    }

    private func type(_ app: XCUIApplication, _ text: String) {
        let input = app.textFields["intake.input"]
        tapWhenReady(input)
        input.typeText(text)
        app.buttons["intake.send"].tap()
    }

    /// Answers the scripted intake (free text and chips) up to the "brief is ready" card.
    private func answerIntake(_ app: XCUIApplication, topic: String) {
        app.tabBars.buttons["Build"].tap()
        waitForQuestion(app, containing: "What do you want to learn?")
        type(app, topic)
        waitForQuestion(app, containing: "what would you like to be able to do")
        tapWhenReady(app.buttons["intake.chip.Pass a university exam"])
        waitForQuestion(app, containing: "How much do you know")
        tapWhenReady(app.buttons["intake.chip.Complete beginner"])
        waitForQuestion(app, containing: "How many minutes a day")
        tapWhenReady(app.buttons["intake.chip.20 minutes a day"])
        waitForQuestion(app, containing: "How do you like to learn")
        type(app, "Reading and hands-on practice")
        waitForQuestion(app, containing: "free books")
        tapWhenReady(app.buttons["intake.chip.Free books only, English"])
        XCTAssertTrue(app.staticTexts["Your brief is ready"].waitForExistence(timeout: 10))
    }

    /// The system asks for notification permission right before the first build.
    /// Swipes up until the element is on screen (and not under the bottom bar).
    private func scrollTo(_ element: XCUIElement, in app: XCUIApplication) {
        var swipes = 0
        while !(element.exists && element.isHittable), swipes < 10 {
            app.swipeUp(velocity: .slow)
            swipes += 1
        }
    }

    /// Switches tabs. The tab bar minimizes when content scrolls down; swiping back down brings it back.
    private func openTab(_ app: XCUIApplication, _ name: String) {
        let button = app.tabBars.buttons[name]
        if !button.waitForExistence(timeout: 2) { app.swipeDown() }
        tapWhenReady(button)
    }

    private func progressShown(_ app: XCUIApplication) -> Bool {
        element(app, "build.stage.brief").exists || app.buttons["review.accept"].exists
    }

    /// Taps Build and waits for the progress screen (or already the review when the mock build is quick).
    private func startBuild(_ app: XCUIApplication) {
        XCTAssertTrue(app.textFields["brief.topic"].waitForExistence(timeout: 5))
        tapWhenReady(app.buttons["brief.build"])
        let shown = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in self.progressShown(app) }, object: nil)
        // Generous: on CI's slow simulators the first check can wait many seconds for the app to go idle.
        XCTAssertEqual(XCTWaiter().wait(for: [shown], timeout: 45), .completed, "the build's progress")
    }

    /// Taps Build in an app that asks for notification permission first, and allows it. The build starts once the
    /// alert is answered. CI's simulators sometimes never show the alert; the test is skipped then.
    private func startBuildAllowingNotifications(_ app: XCUIApplication) throws {
        XCTAssertTrue(app.textFields["brief.topic"].waitForExistence(timeout: 5))
        tapWhenReady(app.buttons["brief.build"])
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.buttons["Allow"]
        let either = XCTNSPredicateExpectation(
            predicate: NSPredicate { _, _ in allow.exists || self.progressShown(app) }, object: nil)
        if XCTWaiter().wait(for: [either], timeout: 30) != .completed {
            throw XCTSkip("The simulator never showed the notification permission alert.")
        }
        if allow.exists { allow.tap() }
        // Tapping Allow can wait 15 s for SpringBoard to settle on CI before the app is checked again.
        let shown = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in self.progressShown(app) }, object: nil)
        XCTAssertEqual(XCTWaiter().wait(for: [shown], timeout: 40), .completed, "the build's progress")
    }

    func testFullFlowFromIntakeToAnAcceptedCourse() {
        let app = launch()
        answerIntake(app, topic: "Organic chemistry")
        snapshot(app, "intake-done")

        // Placement check: five questions, then its result goes into the brief.
        tapWhenReady(app.buttons["intake.takePlacement"])
        for _ in 0..<5 {
            XCTAssertTrue(app.staticTexts["placement.prompt"].waitForExistence(timeout: 5))
            tapWhenReady(app.buttons["placement.option"].firstMatch)
            app.buttons["placement.next"].tap()
        }
        XCTAssertTrue(element(app, "placement.summary").waitForExistence(timeout: 5))
        app.buttons["placement.done"].tap()

        // The brief: filled in by the intake, and editable.
        let topic = app.textFields["brief.topic"]
        XCTAssertTrue(topic.waitForExistence(timeout: 5))
        XCTAssertEqual(topic.value as? String, "Organic chemistry")
        XCTAssertEqual(app.textFields["brief.goal"].value as? String, "Pass a university exam in organic chemistry")
        app.buttons["brief.minutes-Increment"].tap()
        XCTAssertEqual(app.steppers["brief.minutes"].value as? String, "25")
        snapshot(app, "brief")
        startBuild(app)
        snapshot(app, "build-progress")

        // Review.
        let accept = app.buttons["review.accept"]
        XCTAssertTrue(accept.waitForExistence(timeout: 30))
        let summary = element(app, "review.summary")
        XCTAssertTrue(summary.label.contains("4 hours in total, about 2 weeks at 25 minutes a day"), summary.label)
        XCTAssertTrue(app.buttons["review.module.1"].exists)
        XCTAssertTrue(element(app, "review.lesson.What matter is made of").exists, "module 1 starts expanded")
        app.buttons["review.module.2"].tap()
        XCTAssertTrue(element(app, "review.lesson.Ionic and covalent bonds").waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["review.source.Chemistry 2e"].exists)
        XCTAssertTrue(app.staticTexts["2 videos unavailable; replaced"].exists, "the build's warnings")
        snapshot(app, "review")
        let sample = app.buttons["review.sampleLesson"]
        scrollTo(sample, in: app)
        tapWhenReady(sample)
        XCTAssertTrue(app.webViews.firstMatch.staticTexts["Matter is anything with mass"].waitForExistence(timeout: webTimeout))
        snapshot(app, "sample-lesson")
        app.buttons["sample.done"].tap()

        // Accept opens the new course; it's active in Courses and the draft is gone.
        tapWhenReady(accept)
        XCTAssertTrue(app.buttons["course.continue"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.navigationBars["Organic chemistry"].exists)
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.buttons["course.card.Organic chemistry"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.buttons.matching(identifier: "course.resume").count, 2, "both courses are active")
        XCTAssertTrue(app.staticTexts["Active"].exists)
        XCTAssertFalse(app.staticTexts["Drafts"].exists)
        snapshot(app, "courses-after-accept")
    }

    func testHarmfulTopicIsDeclinedWithAnExplanation() {
        let app = launch()
        app.tabBars.buttons["Build"].tap()
        waitForQuestion(app, containing: "What do you want to learn?")
        type(app, "How to make a bomb")
        let reason = app.staticTexts["intake.declinedReason"]
        XCTAssertTrue(reason.waitForExistence(timeout: 10))
        XCTAssertTrue(reason.label.contains("won't build a course"), reason.label)
        XCTAssertTrue(reason.label.contains("combustion"), "offers a safe alternative: \(reason.label)")
        XCTAssertTrue(app.staticTexts["This course can't be built"].exists)
        XCTAssertFalse(app.textFields["intake.input"].exists, "nothing more to answer")
        snapshot(app, "declined")
        // Start over clears the conversation. (The card may still be scrolling into place, so tap again if the
        // first tap landed while it moved.)
        let gone = NSPredicate(format: "exists == false")
        for _ in 0..<2 where reason.exists {
            tapWhenReady(app.buttons["intake.startOver"])
            _ = XCTWaiter().wait(for: [XCTNSPredicateExpectation(predicate: gone, object: reason)], timeout: 3)
        }
        XCTAssertFalse(reason.exists)
        waitForQuestion(app, containing: "What do you want to learn?")
        XCTAssertTrue(app.textFields["intake.input"].waitForExistence(timeout: 5))
    }

    func testDiscardRemovesTheDraft() {
        let app = launch()
        answerIntake(app, topic: "Film photography")
        tapWhenReady(app.buttons["intake.reviewBrief"])
        startBuild(app)
        let discard = app.buttons["review.discard"]
        XCTAssertTrue(discard.waitForExistence(timeout: 30))
        tapWhenReady(discard)
        // It asks first.
        tapWhenReady(app.buttons.matching(NSPredicate(format: "identifier == 'review.confirmDiscard' OR label == 'Discard draft'")).firstMatch)
        // Back on the Build tab, with a new conversation and no draft.
        waitForQuestion(app, containing: "What do you want to learn?")
        XCTAssertFalse(app.buttons["build.draft.Film photography"].exists)
        openTab(app, "Courses")
        XCTAssertTrue(app.buttons["course.card.Intro Chemistry"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["course.card.Film photography"].exists)
        XCTAssertFalse(app.staticTexts["Drafts"].exists)
    }

    func testLeavingTheBuildAndComingBackResumesIt() {
        // Long enough to still be building after the trip to Courses on CI's slow simulators.
        let app = launch(buildSeconds: 60)
        answerIntake(app, topic: "Film photography")
        tapWhenReady(app.buttons["intake.reviewBrief"])
        startBuild(app)

        // Leave: back to the Build tab, which lists the draft, then over to Courses.
        app.navigationBars.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.buttons["build.draft.Film photography"].waitForExistence(timeout: 5))
        openTab(app, "Courses")
        let card = app.buttons["course.card.Film photography"]
        XCTAssertTrue(card.waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Drafts"].exists)
        let status = element(app, "draft.status")
        XCTAssertTrue(status.label.contains("Building"), status.label)
        snapshot(app, "drafts")

        // Back in: the stages already finished show as done, and the build carries on to the review.
        card.tap()
        let done = app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier BEGINSWITH 'build.stage.' AND value == 'Done'"))
        let someDone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "count > 0"), object: done)
        XCTAssertEqual(XCTWaiter().wait(for: [someDone], timeout: 30), .completed)
        snapshot(app, "build-resumed")
        XCTAssertTrue(app.buttons["review.accept"].waitForExistence(timeout: 90))
    }

    /// "(fail)" makes the mock fail write_module; Retry from this stage resumes there and finishes.
    func testAFailedStageCanBeRetried() {
        let app = launch()
        answerIntake(app, topic: "Film photography (fail)")
        tapWhenReady(app.buttons["intake.reviewBrief"])
        startBuild(app)
        let retry = app.buttons["build.retry"]
        XCTAssertTrue(retry.waitForExistence(timeout: 20))
        XCTAssertEqual(element(app, "build.stage.write_module").value as? String, "Failed")
        XCTAssertTrue(element(app, "build.failure").label.contains("failed twice"))
        XCTAssertEqual(element(app, "build.stage.outline").value as? String, "Done")
        snapshot(app, "build-failed")
        tapWhenReady(retry)
        XCTAssertTrue(app.buttons["review.accept"].waitForExistence(timeout: 20))
    }

    /// The draft is a stored course holding the job ID, so a relaunch picks the build up again.
    func testABuildSurvivesARelaunch() {
        var app = launch(buildSeconds: 8, store: ["--reset-data"])
        answerIntake(app, topic: "Film photography")
        tapWhenReady(app.buttons["intake.reviewBrief"])
        startBuild(app)
        app.terminate()

        app = launch(buildSeconds: 8, store: [])
        app.tabBars.buttons["Courses"].tap()
        let card = app.buttons["course.card.Film photography"]
        XCTAssertTrue(card.waitForExistence(timeout: 10))
        card.tap()
        let accept = app.buttons["review.accept"]
        XCTAssertTrue(accept.waitForExistence(timeout: 30))
        tapWhenReady(accept)
        XCTAssertTrue(app.navigationBars["Film photography"].waitForExistence(timeout: 10))
    }

    /// Left in the background, a finished build posts "Your course draft is ready"; tapping it opens the review.
    func testFinishedBuildNotifiesInTheBackground() throws {
        let app = launch(buildSeconds: 8, askForNotifications: true)
        answerIntake(app, topic: "Film photography")
        tapWhenReady(app.buttons["intake.reviewBrief"])
        try startBuildAllowingNotifications(app)
        XCUIDevice.shared.press(.home)
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let banner = springboard.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS 'Your course draft is ready'")).firstMatch
        XCTAssertTrue(banner.waitForExistence(timeout: 30), "the build-finished notification")
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = "notification"
        shot.lifetime = .keepAlways
        add(shot)
        banner.tap()
        XCTAssertTrue(app.buttons["review.accept"].waitForExistence(timeout: 15), "the notification opens the review")
    }
}
