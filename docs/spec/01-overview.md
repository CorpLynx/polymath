## Overview

This app turns any subject a person wants to learn, such as chemistry, Latin, quantum cryptography, photography, painting or poetry, into a structured course with spaced review, mastery checks and an AI tutor. It is an iPhone app (iOS 26+, distributed through TestFlight first) backed by a small Python server that runs the AI course-building pipeline.

### How to use this spec with an AI IDE

- Build in the order of the Milestones section. Finish and verify each milestone before starting the next.
- Treat MUST and SHOULD literally. MUST is required for the milestone to pass. SHOULD is expected unless it blocks progress.
- Where this spec gives a type, field or endpoint name, use it exactly so the app and backend agree.
- Where this spec is silent, choose the simplest option that fits Apple’s current SwiftUI conventions, and record the choice in `DECISIONS.md` at the repo root.
- Keep API keys out of the iOS app. All model calls go through the backend.
- Read the Glossary and settle the Open decisions table (both near the end) before starting M0.
- The spec is long. Split it into `docs/spec/` files, one per top-level section, with an index file. For each milestone, give the IDE only the sections that milestone touches plus the Glossary, rather than the whole spec every time.

### Product goals

1. Build a usable course from a short guided conversation in under 10 minutes of the user’s time.
2. Make daily study frictionless: open the app, tap Start, finish a 10–25 minute session.
3. Make learning stick through retrieval practice, spaced repetition and mastery gates, not passive reading.
4. Ground every course in credible, legally available sources, with AI-written material clearly marked.
5. Feel modern and alive: Liquid Glass surfaces, fluid transitions, satisfying progress animations.

### Non-goals for v1

- Android, web or iPad-specific layouts (iPad runs the iPhone layout).
- User accounts, social features or course sharing.
- Downloading copyrighted books from unlicensed sources. The pipeline uses only the sources listed in Content sourcing.
- Payments or subscriptions.
- Live video or real-time audio tutoring.
