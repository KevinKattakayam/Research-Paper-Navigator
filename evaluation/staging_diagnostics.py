"""Safe operation labels for the hosted acceptance tools."""

from contextlib import contextmanager

from navigator.cloud_errors import ERROR_CODES


class AcceptanceFailure(RuntimeError):
    def __init__(self, operation, detail, *, status=None, provider_code=None):
        super().__init__(detail)
        self.operation = operation
        self.status = status
        self.provider_code = provider_code

    def report(self):
        fields = [self.operation]
        if type(self.status) is int and 100 <= self.status <= 599:
            fields.append(f"HTTP {self.status}")
        if isinstance(self.provider_code, str) and self.provider_code in ERROR_CODES:
            fields.append(self.provider_code)
        return f"{' / '.join(fields)}: {self}"


@contextmanager
def operation(label):
    try:
        yield
    except AcceptanceFailure:
        raise
    except Exception as error:
        # Outer operations can be mocked or raise transport exceptions with raw secrets.
        # Only known error metadata and the class name cross the reporting boundary.
        raise AcceptanceFailure(
            label, type(error).__name__, status=getattr(error, "status", None),
            provider_code=getattr(error, "provider_code", None),
        ) from error


def failure_reports(error):
    """Preserve the original failure when a cleanup failure supersedes it."""
    reports = []
    while error is not None:
        if isinstance(error, AcceptanceFailure):
            reports.append(error.report())
        error = error.__context__
    return list(reversed(reports))
