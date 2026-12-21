## Course-builder pipeline

A build runs eight stages in the arq worker and SHOULD finish in under 10 minutes. A critic stage checks the draft before the user sees it, and the user’s Revise loops back to the outline.

*Diagram: Nothing reaches the learner until the critic and the user approve it (course-builder pipeline · 8 stages, critic loop, revise loop)*

1 Brief + classify\
2 Curriculum map\
3 Discover sources\
4 Verify + rank\
5 Outline course\
6 Write module 1\
7 Critic check\
8 Your review\
Active course\
fix, up to 2 rounds\
accept\
revise with your instructions

Each stage is an idempotent `async def run(ctx: BuildContext) -> StageResult` that saves its output, so a failed build resumes from the last finished stage. Prompts live in `backend/app/pipeline/prompts/` as versioned Markdown files.

| Stage | What it does | Output |
| --- | --- | --- |
| 1 Brief + classify | Normalizes the brief, picks a subject archetype (table below), computes total hours from minutes per day and target date | `Brief`, `archetype` |
| 2 Curriculum map | Writes learning objectives with Bloom levels and a prerequisite graph; drops objectives the placement check showed as known; adds prerequisite modules where needed | `ObjectiveGraph` |
| 3 Discover sources | Queries the source adapters and web search in parallel, 10–30 candidates per objective cluster | candidate list |
| 4 Verify + rank | Applies the source policy: fetch checks, denylist, scoring; picks one core text plus supporting readings and videos, each with locators | `Source[]` |
| 5 Outline course | 4–12 modules, lessons of 10–25 minutes, lesson kinds from the archetype mix, each lesson tied to objectives and `SourceRef`s; flags if hours exceed the target date | outline |
| 6 Write module 1 | Lesson bodies, inline checks, lesson quizzes, cards, gate question pool, critique rubrics; marks one sample lesson for review | module 1 content |
| 7 Critic check | A separate model call with a checklist: every objective taught and gated, prerequisites in order, claims grounded, difficulty fits the level, time fits. Problems go back to stage 6 (or 5) for up to 2 rounds; anything left becomes a `buildReport` warning | verified package |
| 8 Your review | Accept, tweak items, Revise (re-runs from stage 5 with the instructions, keeps unchanged items’ IDs stable, returns a change summary) or Discard | accepted `CoursePackage` |

### Subject archetypes

The archetype sets the default lesson mix and any special handling. The mix is a starting point the outline stage may adjust.

| Archetype | Examples | Default lesson mix | Special handling |
| --- | --- | --- | --- |
| Conceptual science | Chemistry, biology, physics | Read 50%, practice 30%, watch 20% | Worked problems with units, chemistry notation, links to interactive simulations; home experiments only when clearly safe |
| Language | Latin | Read 40%, practice 50%, watch 10% | Vocabulary cards ranked by frequency, morphology drills with typed answers, AI-written graded readings that progress to real texts from Gutenberg and Perseus |
| Technical and mathematical | Quantum cryptography | Read 40%, practice 40%, project 20% | Prerequisite modules (for example linear algebra, probability, classical cryptography), step-by-step derivations, optional coding projects |
| Visual craft | Photography, painting | Watch 30%, project 40%, critique 20%, read 10% | An assignment per module with a critique lesson; studying master works through museum and gallery links |
| Writing craft | Poetry, fiction | Read 40%, project 30%, critique 30% | Reading public domain and linked works, imitation and form exercises, critique of the learner’s drafts |
