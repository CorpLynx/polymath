## State machines

Build jobs and modules change state only along these transitions. Implement each as an enum with a single `transition(to:)` function that rejects any other move, and unit-test every allowed and forbidden pair.

*Diagram: Every build and module moves through a small set of explicit states (state machines · build job and module)*

Build job\
queued\
running\
succeeded\
needs\_input\
failed\
over budget / scope narrowed\
stage failed / retry from stage\
Any unfinished state moves to cancelled when the user cancels.\
Module\
locked\
available\
inProgress\
mastered\
previous gate passed\
first lesson opened\
gate passed\
gate failed: remediation, then retake\
Module 1 starts as available.

Course status is simpler: draft becomes active on Accept; active and paused switch freely; active becomes completed when the capstone gate is passed; any status except draft can be archived, and archived returns to its previous status.
