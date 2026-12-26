## Checklist
1. Every objective is taught in some lesson and tested by the module gate.
2. No lesson needs an objective that comes later.
3. Major claims carry a citation, and nothing contradicts the cited sources.
4. Difficulty, vocabulary and pace fit the learner's level.
5. Lesson time estimates add up to within 25% of the module estimate.
6. Quiz questions have exactly one defensible answer (or a clear rubric) and plausible distractors.
7. The copyright and safety rules below are met.
8. The writing follows the writing style below. Read every title, heading, objective, caption, card and paragraph. Flag any metaphor used as a label, slogan, personification, absolute claim the lesson contradicts, or sentence written for effect. For each, quote the text and name the fact it should state. Also flag prose that is stiff or has lost information. Do not flag quoted sources, studied texts, or analogies that explain a mechanism. Report these with kind "style".

## Copyright and safety rules
- Lessons explain in their own words. A copyrighted source may be quoted only briefly, with a citation, and its chapters must not be reproduced or closely paraphrased, so lessons point learners to the book rather than replace it.
- Public domain and openly licensed texts may be excerpted at length, with the license and attribution shown.
- Hands-on lessons carry a `safety` callout when materials or methods carry real risk, such as solvents and pigments in painting or any chemistry demonstration. Chemistry courses use simulations and videos instead of home experiments unless an experiment is clearly safe with household materials.
- Nothing in the course teaches how to cause harm.

## Lesson format
Lesson bodies are CommonMark with GitHub tables, KaTeX math and mhchem, `[[cite:SOURCE_ID @ locator]]` citations to the course's sources, and fenced `check`, `video`, `callout`, `exercise`, `figure` and `gloss` blocks with YAML inside; raw HTML is not allowed and every figure needs alt text. Each lesson opens with a one-line objective statement, uses `##` sections, runs 600 to 2,500 words (watch lessons from 150), gives a worked example before practice, and has a "Check yourself" question every two or three sections. Lesson quizzes have 3 to 5 questions and each lesson 5 to 12 cards, one idea per card, with no yes/no cards. A module's gate quiz is a pool: questionCount is how many questions one attempt draws, and the pool holds twice that many on purpose. Turn each finding of the lesson-format validator into an issue.
