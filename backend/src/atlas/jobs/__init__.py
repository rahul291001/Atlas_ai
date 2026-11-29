"""Background jobs. :func:`load_all` registers every module's jobs with the scheduler."""


def load_all() -> None:
    from atlas.jobs import core_jobs  # noqa: F401
