"""Custom exceptions for clean API error handling."""

from __future__ import annotations


class PulseBIError(Exception):
    """Base application exception."""

    def __init__(self, message: str, status_code: int = 400, code: str = "PULSEBI_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class UnsafeQueryError(PulseBIError):
    """Raised when a SQL query violates read-only safety rules."""

    def __init__(self, message: str = "Only read-only SELECT queries are permitted."):
        super().__init__(message=message, status_code=403, code="UNSAFE_SQL_QUERY")


class QueryExecutionError(PulseBIError):
    """Raised when a SQLite query fails to execute."""

    def __init__(self, message: str):
        super().__init__(message=message, status_code=400, code="QUERY_EXECUTION_ERROR")


class DataNotFoundError(PulseBIError):
    """Raised when requested business data is not available."""

    def __init__(self, message: str):
        super().__init__(message=message, status_code=404, code="DATA_NOT_FOUND")


class LLMProviderError(PulseBIError):
    """Raised when an external LLM API call fails."""

    def __init__(self, message: str):
        super().__init__(message=message, status_code=502, code="LLM_PROVIDER_ERROR")
