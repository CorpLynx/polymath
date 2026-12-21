## Glossary

Use these terms consistently in code, UI copy and commits.

| Term | Meaning |
| --- | --- |
| Archetype | The kind of subject (conceptual science, language, technical, visual craft, writing craft); sets the lesson mix |
| Brief | The structured summary of what the learner wants, produced by the intake chat |
| Build | One background job that turns a brief into a course package |
| Capstone | The final project module of a course |
| Card | One flashcard with FSRS scheduling state |
| Core text | The single main source a course is built around |
| Course package | The JSON the backend returns (`CoursePackage`); imported into SwiftData on Accept |
| Course snapshot | Structure, IDs and mastery sent to the backend when a started course is changed; no notes or answers |
| Critic | The pipeline stage that checks a draft against the checklist before the learner sees it |
| Gate | The quiz that ends a module; passing it marks the module mastered and unlocks the next |
| Locator | Where in a source a lesson points: chapter, page range or video timestamps |
| Maintenance | A finished course’s state: reviews continue, no new content |
| Mastery | Share of a module’s or course’s objectives answered correctly on the latest gate attempt |
| Model role | planner, writer, fast or vision; mapped to a concrete model per provider |
| Objective | One measurable thing the learner should be able to do |
| Progress | Share of lesson time completed, plus passed gates |
| Resume point | The lesson and position where the learner last stopped |
| Session | One run of the session player from Today |
| Stage | One step of the build pipeline |
| Streak freeze | An automatic pass that keeps a streak alive through one missed day |
