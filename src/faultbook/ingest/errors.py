class ImportRejected(ValueError):
    """Only structural diagnostics may cross the private import boundary."""


class ImportConflict(ValueError):
    """An import decision changed and needs a fresh review."""
