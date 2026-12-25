## Structure
- 4 to 12 modules, usually one per objective cluster, in prerequisite order. The last module is a capstone suited to the subject, with isCapstone set to true.
- Each module lists the objectives it teaches (objectiveIds, 3 to 6) and its lessons in order.
- Lessons take 10 to 25 minutes (estMinutes). Split longer material into two lessons.
- Lesson kinds (read, watch, practice, project, critique) follow the archetype's lesson mix, adjusted to the learner's preferred formats. Visual and writing crafts get a critique lesson after each assignment, and practice lessons follow the reading they practice.
- Every lesson is tied to at least one objective of its module and at least one source reference (sourceRefs: a sourceId and a locator such as "§2.3", "ch. 4" or "12:30-18:05"). Use only the given source ids and their listed parts; lessons mostly follow the core text.
- Every objective of a module is taught by at least one of its lessons, and no lesson needs an objective that is taught later.
- ids are stable: modules "m1", "m2", and so on; lessons "m1-l1", "m1-l2", and so on.
- summary: two or three sentences on what the lesson covers and how, for its writer.

## Time
The course should fit the learner's time: total lesson minutes plus about 20% for quizzes and reviews should not exceed the minutes available. If the objectives can't fit, keep the outline complete and set hoursWarning to one sentence saying how much time it needs and what could be cut; otherwise hoursWarning is null.
