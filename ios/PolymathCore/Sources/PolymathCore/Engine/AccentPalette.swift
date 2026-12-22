import Foundation

/// Course accent colors from `Course.accentHue`, with saturation and brightness fixed per appearance.
///
/// `vivid` is for rings and icons: at least 3:1 against the background for every hue (WCAG non-text contrast).
/// `fill` is the darker tint behind prominent buttons: white text on it reaches 4.5:1 for every hue.
/// AccentPaletteTests checks both around the whole hue circle.
public enum AccentPalette {
    public struct RGB: Hashable, Sendable {
        public var r, g, b: Double
    }

    public enum Appearance: Sendable, CaseIterable { case light, dark }
    public enum Role: Sendable, CaseIterable { case vivid, fill }

    public static func hsb(_ appearance: Appearance, _ role: Role) -> (saturation: Double, brightness: Double) {
        switch (appearance, role) {
        case (.light, .vivid): (0.80, 0.60)
        case (.dark, .vivid): (0.55, 0.95)
        case (.light, .fill): (0.75, 0.45)
        case (.dark, .fill): (0.70, 0.42)
        }
    }

    public static func color(hue: Double, _ appearance: Appearance, _ role: Role) -> RGB {
        let (s, v) = hsb(appearance, role)
        return rgb(hue: hue, saturation: s, brightness: v)
    }

    public static func rgb(hue: Double, saturation s: Double, brightness v: Double) -> RGB {
        let h = (hue - hue.rounded(.down)) * 6
        let i = Int(h) % 6
        let f = h - h.rounded(.down)
        let p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f))
        switch i {
        case 0: return RGB(r: v, g: t, b: p)
        case 1: return RGB(r: q, g: v, b: p)
        case 2: return RGB(r: p, g: v, b: t)
        case 3: return RGB(r: p, g: q, b: v)
        case 4: return RGB(r: t, g: p, b: v)
        default: return RGB(r: v, g: p, b: q)
        }
    }

    /// WCAG 2 relative luminance.
    public static func luminance(_ c: RGB) -> Double {
        func lin(_ x: Double) -> Double { x <= 0.04045 ? x / 12.92 : pow((x + 0.055) / 1.055, 2.4) }
        return 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b)
    }

    /// WCAG 2 contrast ratio, 1...21.
    public static func contrast(_ a: RGB, _ b: RGB) -> Double {
        let (la, lb) = (luminance(a), luminance(b))
        return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
    }
}
