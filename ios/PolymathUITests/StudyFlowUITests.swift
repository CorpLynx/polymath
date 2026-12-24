import XCTest

/// M2 flows: the planned session, card review, gates, catch-up, highlights, stats.
@MainActor
final class StudyFlowUITests: XCTestCase {
    private let webTimeout: TimeInterval = 30

    override func setUp() async throws {
        continueAfterFailure = false
    }

    private func launch(_ extra: [String]) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["--skip-launch-animation", "--mock-api", "--in-memory-store", "--skip-onboarding"] + extra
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

    func testTodayPlansTheFirstLessonAndTheSessionCompletes() {
        let app = launch([])
        let summary = app.staticTexts["today.sessionSummary"]
        XCTAssertTrue(summary.waitForExistence(timeout: 10))
        XCTAssertEqual(summary.label, "15 min · 1 lesson")
        XCTAssertTrue(app.staticTexts["Start a streak today"].exists)
        snapshot(app, "today")
        app.buttons["today.start"].tap()

        XCTAssertTrue(app.webViews.firstMatch.staticTexts["Matter is anything with mass"].waitForExistence(timeout: webTimeout))
        tapWhenReady(app.buttons["lesson.markComplete"])
        tapWhenReady(app.buttons["lesson.continueSession"])
        XCTAssertTrue(app.staticTexts["session.summary"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["session.summary"].label, "Session complete")
        snapshot(app, "session-summary")
        app.buttons["session.done"].tap()
        // The finished lesson's nine cards and its quiz are next.
        let next = app.staticTexts["today.sessionSummary"]
        XCTAssertTrue(next.waitForExistence(timeout: 5))
        XCTAssertTrue(next.label.contains("9 new cards"), next.label)
        XCTAssertTrue(next.label.contains("1 quiz"), next.label)
    }

    func testReviewFlipsAndRatingsShowIntervals() {
        let app = launch(["--seed-due-reviews"])
        app.tabBars.buttons["Study"].tap()
        let all = app.buttons["study.reviewAll"]
        XCTAssertTrue(all.waitForExistence(timeout: 10))
        XCTAssertTrue(all.label.contains("9 due"), all.label)
        all.tap()

        XCTAssertTrue(app.buttons["review.show"].waitForExistence(timeout: 5))
        snapshot(app, "review-front")
        app.buttons["review.show"].tap()
        let good = app.buttons["review.rate.Good"]
        XCTAssertTrue(good.waitForExistence(timeout: 5))
        // Card in its last learning step: Again goes back to the 1-minute step, Good graduates to days.
        XCTAssertTrue(app.buttons["review.rate.Again"].label.contains("1 minute"), app.buttons["review.rate.Again"].label)
        XCTAssertTrue(good.label.contains("day"), good.label)
        snapshot(app, "review-back")
        good.tap()
        for _ in 0..<8 {
            XCTAssertTrue(app.buttons["review.show"].waitForExistence(timeout: 5))
            app.buttons["review.show"].tap()
            app.buttons["review.rate.Easy"].tap()
        }
        XCTAssertTrue(app.staticTexts["Review done"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["9 cards · 100% remembered"].exists)
    }

    func testFailedGateListsMissedObjectivesAndWaits() {
        let app = launch(["--seed-gate-ready"])
        app.tabBars.buttons["Courses"].tap()
        app.buttons["course.card.Intro Chemistry"].tap()
        let gate = app.buttons["module.1.gate"]
        XCTAssertTrue(gate.waitForExistence(timeout: 5))
        XCTAssertTrue(gate.isEnabled)
        gate.tap()
        // Answer all ten questions wrongly or blank-ish: first option, or "x".
        for _ in 0..<10 {
            XCTAssertTrue(app.staticTexts["quiz.prompt"].waitForExistence(timeout: 5))
            let field = app.textFields["quiz.answer"]
            if field.exists {
                field.tap()
                field.typeText("x")
            } else {
                app.buttons["quiz.option"].firstMatch.tap()
            }
            app.buttons["quiz.check"].tap()
            app.buttons["quiz.next"].tap()
        }
        XCTAssertTrue(app.staticTexts["quiz.summary"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["quiz.summary"].label, "Not yet")
        XCTAssertTrue(app.otherElements["quiz.missed"].exists || app.staticTexts["Objectives to work on"].exists)
        snapshot(app, "gate-failed")
        app.buttons["quiz.done"].tap()
        XCTAssertTrue(gate.waitForExistence(timeout: 5))
        XCTAssertFalse(gate.isEnabled, "the retake waits 24 hours")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Retake from'")).firstMatch.exists)
    }

    func testCatchUpPlanIsOfferedAfterABreak() {
        let app = launch(["--seed-backlog"])
        let offer = app.buttons["today.catchUp"]
        XCTAssertTrue(offer.waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH '62 reviews piled up'")).firstMatch.exists)
        snapshot(app, "catch-up")
        offer.tap()
        XCTAssertFalse(offer.waitForExistence(timeout: 2))
        // Catch-up: 40 reviews a day (2 × the minimum usual load of 20), no new lesson.
        let summary = app.staticTexts["today.sessionSummary"]
        XCTAssertTrue(summary.label.hasSuffix("40 reviews"), summary.label)
    }

    func testHighlightFromSelectedTextAppearsInNotes() {
        let app = launch([])
        app.tabBars.buttons["Courses"].tap()
        app.buttons["course.card.Intro Chemistry"].tap()
        app.buttons["course.continue"].tap()
        let web = app.webViews.firstMatch
        let paragraph = web.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Chemistry is the study of matter'")).firstMatch
        XCTAssertTrue(paragraph.waitForExistence(timeout: webTimeout))
        let highlight = app.menuItems["Highlight"].firstMatch
        let button = app.buttons["Highlight"].firstMatch
        // A long press selects a word and shows the edit menu. On CI's slower simulators the first press
        // sometimes selects nothing, so press once more before failing.
        var menuShown = false
        for _ in 0..<2 where !menuShown {
            paragraph.press(forDuration: 1.2)
            menuShown = highlight.waitForExistence(timeout: 5) || button.exists
        }
        XCTAssertTrue(menuShown, "Highlight is in the selection menu")
        (highlight.exists ? highlight : button).tap()
        sleep(1)
        snapshot(app, "highlighted")
        app.navigationBars.buttons.element(boundBy: 0).tap()
        app.buttons["course.notes"].tap()
        XCTAssertTrue(app.navigationBars["Notes"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["What matter is made of"].exists, "the lesson's section lists the highlight")
        XCTAssertFalse(app.staticTexts["No notes yet"].exists)
        snapshot(app, "notes")
    }

    func testStudyTabStatsQuizzesAndCardBrowser() {
        let app = launch(["--seed-due-reviews"])
        app.tabBars.buttons["Study"].tap()
        XCTAssertTrue(app.buttons["study.quizzes"].waitForExistence(timeout: 10))
        app.swipeUp()
        XCTAssertTrue(app.staticTexts["Reviews due, next 7 days"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Last 12 weeks"].exists)
        snapshot(app, "study")
        app.swipeDown()
        tapWhenReady(app.buttons["study.quizzes"])
        XCTAssertTrue(app.staticTexts["What matter is made of"].waitForExistence(timeout: 5))
        app.navigationBars.buttons.element(boundBy: 0).tap()

        tapWhenReady(app.buttons["study.cards"])
        XCTAssertTrue(app.buttons["cards.add"].waitForExistence(timeout: 5))
        app.buttons["cards.add"].tap()
        let front = app.textFields["card.front"]
        XCTAssertTrue(front.waitForExistence(timeout: 5))
        front.tap()
        front.typeText("What is the symbol for gold?")
        let back = app.textFields["card.back"]
        back.tap()
        back.typeText("Au")
        app.buttons["card.save"].tap()
        let search = app.searchFields.firstMatch
        tapWhenReady(search)
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 5))
        search.typeText("gold")
        XCTAssertTrue(app.staticTexts["What is the symbol for gold?"].waitForExistence(timeout: 5))
    }
}
