"""Tools ATLAS can call. Importing :func:`load_all` registers every module's tools."""


def load_all() -> None:
    # Imported for their registration side effects.
    from atlas.tools import task_tools, memory_tools, system_tools  # noqa: F401
