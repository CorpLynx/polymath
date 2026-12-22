import Foundation
import Observation

enum AppTab: Hashable {
    case today, courses, study, build
}

/// Typed navigation routes, shared by every tab's NavigationStack.
enum Route: Hashable {
    case course(UUID)
    case lesson(UUID)
}

/// Selected tab and each tab's navigation path, so any screen (onboarding, Resume, Next lesson) can navigate.
@MainActor @Observable
final class Router {
    var tab: AppTab = .today
    var todayPath: [Route] = []
    var coursesPath: [Route] = []
    /// A highlight the next lesson to open should scroll to (from Notes).
    var focusHighlight: UUID?

    func path(for tab: AppTab) -> [Route] {
        switch tab {
        case .today: todayPath
        case .courses: coursesPath
        case .study, .build: []
        }
    }

    func setPath(_ path: [Route], for tab: AppTab) {
        switch tab {
        case .today: todayPath = path
        case .courses: coursesPath = path
        case .study, .build: break
        }
    }

    /// Shows a course on the Courses tab, optionally straight into one of its lessons.
    func showCourse(_ id: UUID, lesson: UUID? = nil) {
        tab = .courses
        coursesPath = [.course(id)] + (lesson.map { [.lesson($0)] } ?? [])
    }

    /// Replaces the lesson on top of a tab's stack (Next lesson), or pushes it if a lesson isn't on top.
    func openLesson(_ id: UUID, in tab: AppTab) {
        var path = path(for: tab)
        if case .lesson = path.last { path.removeLast() }
        path.append(.lesson(id))
        setPath(path, for: tab)
    }
}
