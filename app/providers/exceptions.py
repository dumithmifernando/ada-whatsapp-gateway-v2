class NotSupportedByProvider(Exception):
    """Raised when a provider cannot perform a gateway operation."""


class SproutError(Exception):
    def __init__(self, http_status: int, code: str | int, message: str, raw):
        self.http_status = http_status
        self.code = str(code)
        self.message = message
        self.raw = raw
        super().__init__(message)

    @property
    def retryable(self) -> bool:
        return (
            self.code in {"BILLING_UNAVAILABLE", "138004", "138002", "138005"}
            and self.http_status != 403
        )
