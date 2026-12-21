## Bundled sample course

The app ships with one complete course package, `ios/Polymath/Resources/SampleCourse.json`. It gives UI work real data from milestone 1, serves as the onboarding demo, and exercises every lesson kind and state.

**Intro Chemistry** · beginner · 20 min a day · about 6 hours · core text: OpenStax *Chemistry 2e* (CC BY), plus PhET simulations and one embeddable video per module.

| Module | Lessons (kind, minutes) | Gate |
| --- | --- | --- |
| 1 Atoms and the periodic table | What matter is made of (read, 15) · Atomic structure and isotopes (read, 20) · Why the periodic table is shaped that way (watch, 15) · Counting protons, neutrons and electrons (practice, 15) | 10 questions |
| 2 Bonds and molecules | Ionic and covalent bonds (read, 20) · Drawing Lewis structures (practice, 20) · Molecular shape (watch, 15) | 10 questions |
| 3 Reactions and amounts | Writing and balancing equations (read, 20) · The mole (read, 20) · Stoichiometry problems (practice, 25) · Capstone problem set (project, 30) | 12 questions |

- Modules 1 and 2 are fully written (`contentStatus: "ready"`) with 8–10 cards per lesson. Module 3 ships as `pending`, so mock mode exercises on-demand generation.
- The fixture includes a project lesson, an inline `check`, a `safety` callout and a math-heavy lesson, so the renderer’s main paths are covered.
- Video IDs and links are real, embeddable and verified when the fixture is written; nothing in it is a placeholder at release.
- A second, tiny fixture (`SampleLatin.json`, one module) covers the language archetype: typed cards, `gloss` blocks and a short translation exercise.
