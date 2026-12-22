import SwiftUI

// Tab roots that become real screens later: Build in M3.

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
