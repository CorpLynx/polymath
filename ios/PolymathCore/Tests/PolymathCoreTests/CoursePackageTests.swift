import Foundation
import Testing
@testable import PolymathCore

/// The bundled sample course, written by backend/tools/build_sample_course.py from the Pydantic models.
let sampleCourseURL = URL(filePath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appending(path: "Polymath/Resources/SampleCourse.json")

@Suite struct CoursePackageTests {
    let data: Data
    init() throws { data = try Data(contentsOf: sampleCourseURL) }

    @Test func decodesTheSampleCourse() throws {
        let pkg = try CoursePackage.decode(from: data)
        #expect(pkg.course.title == "Intro Chemistry")
        #expect(pkg.course.level == .beginner)
        #expect(pkg.modules.map(\.contentStatus) == [.ready, .ready, .pending])
        #expect(pkg.modules.map { $0.lessons.count } == [4, 3, 4])
        let gate = try #require(pkg.modules[0].gateQuiz)
        #expect(gate.kind == .gate && gate.questionCount == 10 && gate.questions.count == 20)
        #expect(pkg.sources.filter(\.isCore).map(\.id) == ["openstax-chem2e"])
        #expect(pkg.sources[0].sectionURLs["§2.3"]?.hasPrefix("https://openstax.org/") == true)
        let lesson = pkg.modules[0].lessons[1]
        #expect(lesson.objectiveIDs == ["chem-m1-o2", "chem-m1-o3", "chem-m1-o4"])
        #expect(lesson.bodyMarkdown?.hasPrefix("Objective:") == true)
        #expect(lesson.sourceRefs.first == SourceRef(sourceID: "openstax-chem2e", locator: "§2.3"))
        #expect(pkg.modules[2].lessons.allSatisfy { $0.bodyMarkdown == nil && $0.cards.isEmpty })
    }

    /// Every non-null value the backend sends survives decode -> encode, so Swift drops no field. (Pydantic
    /// writes nil optionals as null and Swift leaves them out; both mean "absent".)
    @Test func roundTripKeepsEveryValue() throws {
        let pkg = try CoursePackage.decode(from: data)
        let original = stripNulls(try JSONSerialization.jsonObject(with: data))
        let again = stripNulls(try JSONSerialization.jsonObject(with: JSONEncoder().encode(pkg)))
        let a = keyPaths(original), b = keyPaths(again)
        #expect(a == b, "only in JSON: \(a.subtracting(b).sorted()); only in Swift: \(b.subtracting(a).sorted())")
        #expect(NSDictionary(dictionary: original as! [String: Any]).isEqual(to: again as! [String: Any]))
    }

    @Test func rejectsUnsupportedSchemaVersion() throws {
        var json = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        json["schemaVersion"] = 99
        let bumped = try JSONSerialization.data(withJSONObject: json)
        #expect(throws: CoursePackage.DecodingProblem.unsupportedSchemaVersion(99)) {
            try CoursePackage.decode(from: bumped)
        }
    }

    @Test func listAnswersDecodeForMultiSelect() throws {
        let json = Data("""
            {"id":"q","type":"multiSelect","prompt":"p","options":["a","b","c"],"answer":["a","c"],
             "explanation":"e","objectiveId":"o","difficulty":"easy"}
            """.utf8)
        let q = try JSONDecoder().decode(QuizQuestion.self, from: json)
        #expect(q.answers == ["a", "c"])
        let back = try JSONSerialization.jsonObject(with: JSONEncoder().encode(q)) as? [String: Any]
        #expect(back?["answer"] as? [String] == ["a", "c"])
    }

    private func stripNulls(_ value: Any) -> Any {
        if let dict = value as? [String: Any] {
            return dict.filter { !($0.value is NSNull) }.mapValues(stripNulls)
        }
        if let list = value as? [Any] { return list.map(stripNulls) }
        return value
    }

    private func keyPaths(_ value: Any, prefix: String = "") -> Set<String> {
        if let dict = value as? [String: Any] {
            return dict.reduce(into: Set<String>()) { acc, kv in
                let path = prefix + "." + kv.key
                acc.insert(path)
                acc.formUnion(keyPaths(kv.value, prefix: path))
            }
        }
        if let list = value as? [Any] {
            return list.reduce(into: Set<String>()) { $0.formUnion(keyPaths($1, prefix: prefix + "[]")) }
        }
        return []
    }
}
