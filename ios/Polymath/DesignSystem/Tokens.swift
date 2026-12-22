import PolymathCore
import SwiftUI

/// Spacing scale in points.
enum Spacing {
    static let xs: CGFloat = 4
    static let s: CGFloat = 8
    static let m: CGFloat = 12
    static let l: CGFloat = 16
    static let xl: CGFloat = 24
    static let xxl: CGFloat = 32
}

/// Corner radii: chips, cards, and sheets or hero cards.
enum Radius {
    static let chip: CGFloat = 12
    static let card: CGFloat = 20
    static let sheet: CGFloat = 28
}

enum RingWidth {
    static let card: CGFloat = 10
    static let row: CGFloat = 6
}

extension Color {
    /// A course's accent from its hue. Saturation and brightness are fixed per appearance (AccentPalette), so
    /// every hue keeps 3:1 against the background and white text on `.fill` keeps 4.5:1.
    init(accentHue hue: Double, role: AccentPalette.Role = .vivid) {
        self.init(uiColor: UIColor { traits in
            let appearance: AccentPalette.Appearance = traits.userInterfaceStyle == .dark ? .dark : .light
            let (s, b) = AccentPalette.hsb(appearance, role)
            return UIColor(hue: hue, saturation: s, brightness: b, alpha: 1)
        })
    }
}

extension AccentPalette {
    /// CSS hex for the lesson renderer.
    static func hex(hue: Double, _ appearance: Appearance) -> String {
        let c = color(hue: hue, appearance, .vivid)
        return String(format: "#%02X%02X%02X", Int(c.r * 255), Int(c.g * 255), Int(c.b * 255))
    }
}

extension Animation {
    /// Spring for progress changes; nil (no animation) when Reduce Motion is on.
    static func progress(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .spring(duration: 0.6, bounce: 0.15)
    }
}
