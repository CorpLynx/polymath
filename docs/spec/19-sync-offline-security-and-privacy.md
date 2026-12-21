## Sync, offline, security and privacy

**Sync.** SwiftData syncs automatically through the user’s private CloudKit database (container `iCloud.<bundle id>`). Conflicts resolve last-writer-wins, which is acceptable because one person uses their own data. `StudyDay` rows are merged by date (sum minutes) when duplicates appear after sync.

**Offline (MUST work with no network):** reviewing cards, reading downloaded lessons, taking multiple-choice quizzes, on-device answer checks, Today and Courses screens. **Needs network:** building and revising courses, tutor, critique, AI grading, generating later modules, and opening linked sources. AI calls made offline queue with a visible “waiting for connection” state, except the tutor, which simply shows it is offline.

**Security.**

- All traffic over HTTPS. The app stores the server URL in `UserDefaults` and the token in the Keychain.
- Tokens are created with a backend CLI command (`python -m app.admin create-token --name iphone`) and stored hashed. Rate limits apply per token.
- Model API keys exist only in the backend’s environment. No secrets in the app bundle or repo; `.env.example` lists the variables.
- App Attest SHOULD be added before any public release.
- The backend treats fetched web pages and user files as untrusted: their text goes into prompts as quoted data, never as instructions, and the pipeline ignores instructions found inside them.

**Privacy.**

- The backend stores no learner profile or progress. Tutor, grading and critique requests carry only the context they need, and request bodies are not logged (only sizes, timings and token counts).
- User-imported files and critique images are deleted from the server once their request completes.
- The app shows which provider handles requests in Settings.
