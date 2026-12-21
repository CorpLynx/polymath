## Design system and motion

The look is native iOS 26 Liquid Glass: content first, glass for controls and floating surfaces, and motion that confirms progress. Check every API named here against the current SDK before use.

### Tokens

| Token | Values |
| --- | --- |
| Spacing | 4, 8, 12, 16, 24, 32 pt |
| Corner radius | 12 (chips), 20 (cards), 28 (sheets and hero cards) |
| Type | SF Pro for UI with Dynamic Type styles; New York (serif) as an optional lesson-reading font |
| Color | System backgrounds; one accent per course from `Course.accentHue` (saturation and brightness fixed per light and dark mode) |
| Ring | 10 pt stroke on course cards, 6 pt in rows, rounded caps, track at 15% opacity of the accent |

### Components (in `DesignSystem/`)

- `GlassCard`: content container using `.glassEffect(in: .rect(cornerRadius: 20))`; groups of cards sit in a `GlassEffectContainer`.
- `ProgressRing(progress:, lineWidth:, accent:)`: animated `trim` with a spring; the center label uses `.contentTransition(.numericText())`.
- `CourseCard`, `StageRow` (build stages), `FlashcardView`, `RatingBar`, `ChipPicker`, `SourceRow`, `EmptyState`.
- Buttons: `.buttonStyle(.glassProminent)` for primary actions, `.glass` for secondary.

### Motion

- Course card to Course page: zoom transition (`.navigationTransition(.zoom(sourceID:in:))` with `.matchedTransitionSource`).
- Rings animate from the previous to the new value whenever progress changes, never from zero on every appear.
- Flashcard flip: 3D rotation on the y axis, 0.35 s, with the back face revealed at 90°.
- Build stages: each row’s spinner morphs into a check mark with `.symbolEffect(.bounce)`.
- Session complete and module mastered: a short keyframe celebration (scale and glow on the ring plus particles), under 1.2 s.
- Haptics through `.sensoryFeedback`: success on lesson complete, light impact on card rating, warning on a failed gate.
- The tab bar minimizes on scroll (`.tabBarMinimizeBehavior(.onScrollDown)`).

### Accessibility (MUST)

- Respect Reduce Motion (replace flips and celebrations with cross-fades) and Reduce Transparency (glass falls back to solid materials).
- Support Dynamic Type up to accessibility sizes; rings show their percentage as text for VoiceOver.
- Minimum contrast 4.5:1 for text on glass; test in light and dark mode.

**Localization:** the v1 interface is English only, but every user-facing string goes through a String Catalog from the start so translation later needs no code changes. Course content can be in another language when the brief’s `language` asks for it.
