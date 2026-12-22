import SwiftUI

/// Content container on Liquid Glass. With Reduce Transparency on, it falls back to a solid, opaque surface.
struct GlassCard<Content: View>: View {
    var cornerRadius: CGFloat = Radius.card
    var tint: Color?
    var padding: CGFloat = Spacing.l
    @ViewBuilder var content: Content

    var body: some View {
        content
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .glassSurface(cornerRadius: cornerRadius, tint: tint)
    }
}

extension View {
    /// Liquid Glass in a rounded rectangle, or a solid secondary background when Reduce Transparency is on.
    func glassSurface(cornerRadius: CGFloat = Radius.card, tint: Color? = nil, interactive: Bool = false) -> some View {
        modifier(GlassSurface(cornerRadius: cornerRadius, tint: tint, interactive: interactive))
    }
}

private struct GlassSurface: ViewModifier {
    let cornerRadius: CGFloat
    let tint: Color?
    let interactive: Bool
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.forceSolidSurfaces) private var forceSolid

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
        if reduceTransparency || forceSolid {
            content.background(Color(uiColor: .secondarySystemGroupedBackground), in: shape)
        } else {
            content.glassEffect(Glass.regular.tint(tint).interactive(interactive), in: shape)
        }
    }
}

#Preview("Glass and solid") {
    VStack(spacing: Spacing.l) {
        GlassCard { Text("Liquid Glass card").font(.headline) }
        GlassCard(tint: Color(accentHue: 0.55).opacity(0.3)) { Text("Tinted with a course accent") }
        GlassCard { Text("Reduce Transparency: solid") }
            .environment(\.forceSolidSurfaces, true)
    }
    .padding()
    .background(LinearGradient(colors: [.orange, .purple], startPoint: .top, endPoint: .bottom))
}

extension EnvironmentValues {
    /// Shows the Reduce Transparency fallback regardless of the system setting (previews and UI tests).
    @Entry var forceSolidSurfaces = false
}
