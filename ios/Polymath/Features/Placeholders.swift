import SwiftUI

// Tab roots that become real screens later: Study in M2, Build in M3.

struct StudyView: View {
    var body: some View {
        NavigationStack {
            ContentUnavailableView(
                "Reviews start soon",
                systemImage: "rectangle.stack",
                description: Text("Flashcard reviews, quizzes and your study stats will live here.")
            )
            .navigationTitle("Study")
        }
    }
}

struct BuildView: View {
    var body: some View {
        NavigationStack {
            ContentUnavailableView(
                "Course builder",
                systemImage: "sparkles",
                description: Text("Building courses isn't available in this version yet. Try the sample course in Courses.")
            )
            .navigationTitle("Build")
        }
    }
}
