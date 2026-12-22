import PolymathCore
import SwiftUI

/// Circular progress with rounded caps on a 15% track. It starts at the current value (no sweep from zero on
/// every appear) and springs to new values; VoiceOver reads the percentage.
struct ProgressRing<Label: View>: View {
    var progress: Double
    var lineWidth: CGFloat = RingWidth.card
    var accent: Color
    var accessibilityName: Text = Text("Progress")
    @ViewBuilder var label: Label

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var shown: Double?

    var body: some View {
        let value = shown ?? progress
        ZStack {
            Circle().stroke(accent.opacity(0.15), lineWidth: lineWidth)
            Circle()
                .trim(from: 0, to: max(0.0001, min(value, 1)))
                .stroke(accent, style: StrokeStyle(lineWidth: lineWidth, lineCap: .round))
                .rotationEffect(.degrees(-90))
                .opacity(value > 0 ? 1 : 0)
            label
        }
        .padding(lineWidth / 2)
        .onAppear { shown = progress }
        .onChange(of: progress) { _, new in
            withAnimation(.progress(reduceMotion: reduceMotion)) { shown = new }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityName)
        .accessibilityValue(Text("\(ProgressMath.percent(progress)) percent"))
    }
}

extension ProgressRing where Label == PercentLabel {
    init(progress: Double, lineWidth: CGFloat = RingWidth.card, accent: Color, font: Font = .title3) {
        self.init(progress: progress, lineWidth: lineWidth, accent: accent) {
            PercentLabel(progress: progress, font: font)
        }
    }
}

/// The ring's center number, rolling between values.
struct PercentLabel: View {
    var progress: Double
    var font: Font

    var body: some View {
        Text("\(ProgressMath.percent(progress))%")
            .font(font.weight(.semibold))
            .monospacedDigit()
            .contentTransition(.numericText(value: progress))
            .animation(.default, value: progress)
            .minimumScaleFactor(0.5)
            .lineLimit(1)
    }
}

#Preview {
    @Previewable @State var value = 0.35
    VStack(spacing: Spacing.xl) {
        HStack(spacing: Spacing.xl) {
            ProgressRing(progress: value, accent: Color(accentHue: 0.55)).frame(width: 96, height: 96)
            ProgressRing(progress: value, lineWidth: RingWidth.row, accent: Color(accentHue: 0.08), font: .caption)
                .frame(width: 44, height: 44)
        }
        Button("Add 15%") { value = min(1, value + 0.15) }.buttonStyle(.glassProminent)
        Button("Reset") { value = 0 }.buttonStyle(.glass)
    }
    .padding()
}
