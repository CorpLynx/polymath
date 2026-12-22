"""Build-job states. Jobs change state only along these transitions (the app mirrors them in PolymathCore)."""

from __future__ import annotations

from enum import StrEnum


class InvalidTransition(ValueError):
    pass


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    NEEDS_INPUT = "needs_input"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    def transition(self, to: JobStatus) -> JobStatus:
        if to not in JOB_TRANSITIONS[self]:
            raise InvalidTransition(f"a {self.value} job can't become {to.value}")
        return to

    @property
    def is_finished(self) -> bool:
        return self in {JobStatus.SUCCEEDED, JobStatus.CANCELLED}


JOB_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.QUEUED: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED}),
    # needs_input: the build would pass its token budget; failed: a stage failed twice.
    JobStatus.RUNNING: frozenset(
        {JobStatus.SUCCEEDED, JobStatus.NEEDS_INPUT, JobStatus.FAILED, JobStatus.CANCELLED}
    ),
    # Scope narrowed by the user: the build continues.
    JobStatus.NEEDS_INPUT: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED}),
    # Retry resumes from the last finished stage. A failed build is unfinished, so it can be cancelled.
    JobStatus.FAILED: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED}),
    JobStatus.SUCCEEDED: frozenset(),
    JobStatus.CANCELLED: frozenset(),
}
