class AppError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class ProviderQuotaError(Exception):
    """The provider refused work because a rate or daily quota was reached."""


class DocumentProcessingError(Exception):
    pass

