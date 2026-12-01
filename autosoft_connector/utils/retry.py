"""Retry decorator with exponential backoff for connector operations.

``retry`` is a decorator factory. It wraps a callable so that exceptions listed
in ``exceptions`` trigger another attempt, sleeping between attempts for
``initial_delay * backoff_factor ** n`` seconds (``n`` starting at 0). Exceptions
that are not configured propagate immediately. When every attempt fails, the
final exception is re-raised unchanged. Successful return values are passed
through untouched.

Standard library only.
"""

from __future__ import annotations

import functools
import time
from typing import Any, Callable, Tuple, Type, TypeVar

__all__ = ["retry"]

F = TypeVar("F", bound=Callable[..., Any])


def _validate_config(
    max_attempts: object,
    initial_delay: object,
    backoff_factor: object,
    exceptions: object,
) -> Tuple[Type[BaseException], ...]:
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int):
        raise TypeError(
            f"max_attempts must be an int, got {type(max_attempts).__name__}"
        )
    if max_attempts < 1:
        raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")
    if isinstance(initial_delay, bool) or not isinstance(initial_delay, (int, float)):
        raise TypeError(
            f"initial_delay must be a number, got {type(initial_delay).__name__}"
        )
    if initial_delay < 0:
        raise ValueError(f"initial_delay must be >= 0, got {initial_delay}")
    if isinstance(backoff_factor, bool) or not isinstance(
        backoff_factor, (int, float)
    ):
        raise TypeError(
            f"backoff_factor must be a number, got {type(backoff_factor).__name__}"
        )
    if backoff_factor < 1:
        raise ValueError(f"backoff_factor must be >= 1, got {backoff_factor}")
    if not isinstance(exceptions, tuple) or not exceptions:
        raise TypeError("exceptions must be a non-empty tuple of exception classes")
    for exc in exceptions:
        if not (isinstance(exc, type) and issubclass(exc, BaseException)):
            raise TypeError(
                f"exceptions must contain only exception classes, got {exc!r}"
            )
    return exceptions


def retry(
    max_attempts: int = 3,
    initial_delay: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: Tuple[Type[BaseException], ...] = (Exception,),
) -> Callable[[F], F]:
    """Return a decorator that retries the wrapped callable on configured errors.

    Args:
        max_attempts: Total number of calls allowed (must be >= 1).
        initial_delay: Seconds to wait after the first failed attempt (>= 0).
        backoff_factor: Multiplier applied to the delay after each failure (>= 1).
        exceptions: Tuple of exception classes that trigger a retry. Any other
            exception propagates immediately.

    Raises:
        TypeError: If an argument has the wrong type.
        ValueError: If an argument is out of range.
    """
    _validate_config(max_attempts, initial_delay, backoff_factor, exceptions)

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except exceptions:
                    if attempt + 1 >= max_attempts:
                        raise
                    time.sleep(initial_delay * backoff_factor**attempt)
            raise AssertionError("unreachable")  # pragma: no cover

        return wrapper  # type: ignore[return-value]

    return decorator
