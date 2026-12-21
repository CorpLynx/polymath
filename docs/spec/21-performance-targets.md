## Performance targets

These are release targets, measured on a two-year-old iPhone and a small VPS (2 vCPU, 4 GB). Miss one and the milestone isn’t done until it is fixed or the target is consciously changed in `DECISIONS.md`.

| Area | Target |
| --- | --- |
| Cold launch to an interactive Today screen | under 1 s |
| Open a cached lesson from a tap | under 300 ms |
| Rate a card to the next card shown | under 100 ms |
| Scrolling Courses, Lesson and Study | no visible hitches at 120 Hz (check with Instruments) |
| Lesson view memory | under 150 MB |
| Storage per course, excluding user files and critique images | under 20 MB |
| Intake turn, response received | under 4 s at the median |
| Tutor, first streamed token | under 2 s at the median |
| AI grading | under 3 s at the median |
| Full course build | under 10 min for 9 in 10 builds |
| Later-module content job | under 3 min |
