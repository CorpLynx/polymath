## Onboarding and system features

The app should pull people back in without nagging, through a short onboarding, at most two notifications a day, widgets, a Live Activity for builds and Shortcuts.

### First launch

1. Welcome: up to three short, skippable screens explaining build, study and review.
2. Connect server: paste the URL and token, or scan a QR code printed by `python -m app.admin create-token --qr`. Test connection before continuing.
3. Daily goal minutes and reminder time. Ask for notification permission on this screen, right after a time is chosen, never at launch.
4. Choose: build a first course, or explore the bundled sample course.
5. If iCloud is unavailable, say plainly that data stays on this device until iCloud is turned on.

### Notifications

- **Daily reminder** at the chosen time, only if today’s session is not done; shows cards due and the next lesson.
- **Build finished**, delivered by APNs push from the backend (`POST /v1/devices` registers the push token). Until APNs is set up, the app polls with `BGAppRefreshTask` and checks on every foreground.
- **Streak at risk** at 8 pm local time if nothing was studied; on by default, easy to turn off.
- Never more than two notifications per day in total. Each kind has its own toggle in Settings.

### Widgets (WidgetKit)

- Small: streak and cards due. Medium: next lesson of the most recent course with its progress ring and a Start button. Lock Screen: a circular ring for today’s goal.
- Buttons use App Intents to deep-link into the app.
- The SwiftData store lives in an App Group container so widgets can read it; widgets refresh after each session and each sync.

### Live Activity (ActivityKit)

- While a course builds, the Lock Screen and Dynamic Island show the current stage and progress.
- Updated locally while the app is in the foreground and by APNs push in the background (SHOULD; falls back to the build-finished notification).

### Shortcuts, Siri and Spotlight

- `AppShortcutsProvider` with “Start my study session”, “Review cards for \<course>” and “How many cards are due?”.
- Courses and lessons are indexed in Core Spotlight.
- Deep links: `polymath://session/start`, `polymath://course/{id}`, `polymath://lesson/{id}`, `polymath://build/{jobId}`.

### Read aloud

- Lessons can be read aloud with `AVSpeechSynthesizer`, highlighting the current sentence and skipping code and math blocks.
- Language courses use the closest available system voice for the target language and say so when no native voice exists (as with Latin).
