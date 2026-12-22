import Testing
@testable import PolymathCore

@Suite struct AccentPaletteTests {
    static let hues = stride(from: 0.0, through: 1.0, by: 0.01).map { $0 }
    let white = AccentPalette.RGB(r: 1, g: 1, b: 1)

    @Test(arguments: AccentPalette.Appearance.allCases)
    func whiteTextOnButtonFillMeetsAA(appearance: AccentPalette.Appearance) {
        let worst = Self.hues.map { AccentPalette.contrast(white, AccentPalette.color(hue: $0, appearance, .fill)) }.min()!
        #expect(worst >= 4.5, "lowest white-on-accent contrast is \(worst)")
    }

    @Test func vividAccentReaches3To1OnTheBackground() {
        let black = AccentPalette.RGB(r: 0, g: 0, b: 0)
        let lightWorst = Self.hues.map { AccentPalette.contrast(AccentPalette.color(hue: $0, .light, .vivid), white) }.min()!
        let darkWorst = Self.hues.map { AccentPalette.contrast(AccentPalette.color(hue: $0, .dark, .vivid), black) }.min()!
        #expect(lightWorst >= 3, "light: \(lightWorst)")
        #expect(darkWorst >= 3, "dark: \(darkWorst)")
    }

    @Test func hsbConversion() {
        #expect(AccentPalette.rgb(hue: 0, saturation: 1, brightness: 1) == .init(r: 1, g: 0, b: 0))
        #expect(AccentPalette.rgb(hue: 1.0 / 3, saturation: 1, brightness: 1) == .init(r: 0, g: 1, b: 0))
        #expect(AccentPalette.rgb(hue: 0.5, saturation: 0, brightness: 0.5) == .init(r: 0.5, g: 0.5, b: 0.5))
        #expect(abs(AccentPalette.contrast(white, .init(r: 0, g: 0, b: 0)) - 21) < 0.001)
    }
}
