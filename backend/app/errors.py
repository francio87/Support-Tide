"""Errors the page shows to people."""
from fastapi import HTTPException


class ApiError(HTTPException):
    """The page translates `code` (frontend/src/i18n) using `params`. `message`, in English, is for the terminal and for
    a language without that code. Errors only a wrong API call can cause are plain HTTPException."""

    def __init__(self, status: int, code: str, message: str, **params: str | int):
        self.message = message
        super().__init__(status, {"code": code, "message": message, "params": params})
