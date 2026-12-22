import Foundation
import PolymathCore
import SwiftData

/// Maps a network CoursePackage onto SwiftData models. The only place DTOs and @Model types meet.
@MainActor
public protocol PackageImporter {
    func importPackage(_ package: CoursePackage, into context: ModelContext) throws -> Course
}

@MainActor
public struct LivePackageImporter: PackageImporter {
    public var status: CourseStatus
    public var originKey: String?

    public init(status: CourseStatus = .active, originKey: String? = nil) {
        self.status = status
        self.originKey = originKey
    }

    public func importPackage(_ package: CoursePackage, into context: ModelContext) throws -> Course {
        let info = package.course
        let course = Course(title: info.title)
        course.originKey = originKey
        course.subject = info.subject
        course.goal = info.goal
        course.level = info.level
        course.lifecycle = CourseLifecycle(status: status)
        course.dailyMinutes = info.dailyMinutes
        course.estimatedHours = info.estimatedHours
        course.symbolName = info.symbolName
        course.accentHue = info.accentHue
        course.language = info.language
        course.packageVersion = package.schemaVersion
        course.placementResult = package.placement
        context.insert(course)

        course.sources = package.sources.map { dto in
            let source = Source()
            source.packageID = dto.id
            source.kindRaw = dto.kind.rawValue
            source.title = dto.title
            source.authors = dto.authors
            source.url = dto.url
            source.providerRaw = dto.provider.rawValue
            source.accessRaw = dto.access.rawValue
            source.license = dto.license
            source.sections = dto.sections
            source.sectionURLs = dto.sectionURLs
            source.aiSummary = dto.aiSummary
            source.isCore = dto.isCore
            return source
        }

        course.modules = package.modules.map { dto in
            let module = Module()
            module.packageID = dto.id
            module.order = dto.order
            module.title = dto.title
            module.summary = dto.summary
            module.objectives = dto.objectives
            module.state = .initial(order: dto.order)
            module.contentStatus = dto.contentStatus
            module.gateQuiz = dto.gateQuiz.map(makeQuiz)
            module.lessons = dto.lessons.enumerated().map { index, lessonDTO in
                makeLesson(lessonDTO, order: index + 1)
            }
            return module
        }
        try context.save()
        return course
    }

    private func makeLesson(_ dto: LessonDTO, order: Int) -> Lesson {
        let lesson = Lesson()
        lesson.packageID = dto.id
        lesson.order = order
        lesson.title = dto.title
        lesson.kind = dto.kind
        lesson.estMinutes = dto.estMinutes
        lesson.objectiveIDs = dto.objectiveIDs
        lesson.bodyMarkdown = dto.bodyMarkdown
        lesson.isAIWritten = dto.isAIWritten
        lesson.sourceRefs = dto.sourceRefs
        lesson.rubric = dto.rubric
        lesson.quiz = dto.quiz.map(makeQuiz)
        lesson.cards = dto.cards.map { cardDTO in
            let card = Card()
            card.packageID = cardDTO.id
            card.front = cardDTO.front
            card.back = cardDTO.back
            card.typeRaw = cardDTO.type.rawValue
            card.tags = cardDTO.tags
            card.imageURL = cardDTO.imageURL
            return card
        }
        return lesson
    }

    private func makeQuiz(_ dto: QuizDTO) -> Quiz {
        let quiz = Quiz()
        quiz.packageID = dto.id
        quiz.kindRaw = dto.kind.rawValue
        quiz.passThreshold = dto.passThreshold
        quiz.questionCount = dto.questionCount
        quiz.questions = dto.questions
        return quiz
    }
}
