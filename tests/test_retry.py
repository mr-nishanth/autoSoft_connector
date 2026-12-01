"""Offline tests for the retry decorator (time.sleep is patched; no real waits)."""

from __future__ import annotations

from typing import Any, List

import pytest

import importlib

from autosoft_connector.utils import retry

retry_module = importlib.import_module("autosoft_connector.utils.retry")


class TransientError(Exception):
    pass


class SubTransientError(TransientError):
    pass


class OtherError(Exception):
    pass


@pytest.fixture
def sleeps(monkeypatch) -> List[float]:
    recorded: List[float] = []
    monkeypatch.setattr(retry_module.time, "sleep", lambda s: recorded.append(s))
    return recorded


def _failing_then_ok(failures: int, exc: BaseException | None = None, value: Any = "ok"):
    state = {"calls": 0}
    error = exc if exc is not None else TransientError("boom")

    def fn(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] <= failures:
            raise error
        return value

    fn.state = state  # type: ignore[attr-defined]
    return fn


def test_success_on_first_call_no_retry_no_sleep(sleeps):
    fn = _failing_then_ok(0, value=42)
    wrapped = retry()(fn)

    assert wrapped() == 42
    assert fn.state["calls"] == 1
    assert sleeps == []


def test_retries_until_success_and_returns_value(sleeps):
    fn = _failing_then_ok(2, exc=TransientError("t"), value="done")
    wrapped = retry(max_attempts=5, exceptions=(TransientError,))(fn)

    assert wrapped() == "done"
    assert fn.state["calls"] == 3
    assert len(sleeps) == 2


def test_exhaustion_reraises_final_exception_same_object(sleeps):
    final = TransientError("final")
    calls: List[BaseException] = []

    @retry(max_attempts=3, exceptions=(TransientError,))
    def always_fail():
        exc = TransientError(f"attempt {len(calls)}")
        calls.append(exc)
        raise exc

    with pytest.raises(TransientError) as info:
        always_fail()

    assert len(calls) == 3
    assert info.value is calls[-1]
    assert len(sleeps) == 2


def test_exhaustion_reraises_exact_instance(sleeps):
    final = TransientError("final")

    def always_fail():
        raise final

    with pytest.raises(TransientError) as info:
        retry(max_attempts=4, exceptions=(TransientError,))(always_fail)()

    assert info.value is final
    assert len(sleeps) == 3


@pytest.mark.parametrize(
    "max_attempts, initial_delay, backoff_factor, expected",
    [
        (3, 1.0, 2.0, [1.0, 2.0]),
        (4, 1.0, 2.0, [1.0, 2.0, 4.0]),
        (5, 0.5, 3.0, [0.5, 1.5, 4.5, 13.5]),
        (3, 0.0, 2.0, [0.0, 0.0]),
        (3, 2.0, 1.0, [2.0, 2.0]),
    ],
)
def test_delay_increases_exponentially(
    sleeps, max_attempts, initial_delay, backoff_factor, expected
):
    def always_fail():
        raise TransientError("x")

    wrapped = retry(
        max_attempts=max_attempts,
        initial_delay=initial_delay,
        backoff_factor=backoff_factor,
        exceptions=(TransientError,),
    )(always_fail)

    with pytest.raises(TransientError):
        wrapped()

    assert sleeps == pytest.approx(expected)


def test_non_configured_exception_propagates_immediately(sleeps):
    fn = _failing_then_ok(5, exc=OtherError("nope"))
    wrapped = retry(max_attempts=5, exceptions=(TransientError,))(fn)

    with pytest.raises(OtherError):
        wrapped()

    assert fn.state["calls"] == 1
    assert sleeps == []


def test_default_exceptions_retries_any_exception(sleeps):
    fn = _failing_then_ok(2, exc=OtherError("any"), value="v")

    assert retry()(fn)() == "v"
    assert fn.state["calls"] == 3


def test_subclass_of_configured_exception_is_retried(sleeps):
    fn = _failing_then_ok(1, exc=SubTransientError("sub"), value="ok")
    wrapped = retry(exceptions=(TransientError,))(fn)

    assert wrapped() == "ok"
    assert fn.state["calls"] == 2


def test_base_exception_not_configured_propagates(sleeps):
    class Stop(BaseException):
        pass

    fn = _failing_then_ok(3, exc=Stop())
    with pytest.raises(Stop):
        retry(max_attempts=3, exceptions=(Exception,))(fn)()

    assert fn.state["calls"] == 1
    assert sleeps == []


def test_default_arguments_three_attempts(sleeps):
    def always_fail():
        raise TransientError("x")

    with pytest.raises(TransientError):
        retry()(always_fail)()

    assert len(sleeps) == 2
    assert sleeps == pytest.approx([1.0, 2.0])


def test_max_attempts_one_no_retry_no_sleep(sleeps):
    fn = _failing_then_ok(1, exc=TransientError("x"))
    wrapped = retry(max_attempts=1, exceptions=(TransientError,))(fn)

    with pytest.raises(TransientError):
        wrapped()

    assert fn.state["calls"] == 1
    assert sleeps == []


def test_positional_and_keyword_args_passed_on_every_attempt(sleeps):
    seen: List[tuple] = []

    @retry(max_attempts=3, exceptions=(TransientError,))
    def fn(a, b, *rest, c, d=4, **extra):
        seen.append((a, b, rest, c, d, dict(extra)))
        if len(seen) < 3:
            raise TransientError("again")
        return "result"

    assert fn(1, 2, 3, c=5, d=6, e=7) == "result"
    assert seen == [(1, 2, (3,), 5, 6, {"e": 7})] * 3


@pytest.mark.parametrize("value", [None, 0, "", [], {"k": 1}, object()])
def test_return_value_preserved(sleeps, value):
    @retry(exceptions=(TransientError,))
    def fn():
        return value

    assert fn() is value


def test_functools_wraps_preserves_metadata(sleeps):
    @retry()
    def documented(x):
        """Docstring here."""
        return x

    assert documented.__name__ == "documented"
    assert documented.__doc__ == "Docstring here."
    assert documented(5) == 5


@pytest.mark.parametrize(
    "kwargs, exc_type",
    [
        ({"max_attempts": 0}, ValueError),
        ({"max_attempts": -1}, ValueError),
        ({"max_attempts": 2.5}, TypeError),
        ({"max_attempts": "3"}, TypeError),
        ({"max_attempts": True}, TypeError),
        ({"initial_delay": -0.1}, ValueError),
        ({"initial_delay": "1"}, TypeError),
        ({"backoff_factor": 0.5}, ValueError),
        ({"backoff_factor": "2"}, TypeError),
        ({"exceptions": TransientError}, TypeError),
        ({"exceptions": [TransientError]}, TypeError),
        ({"exceptions": ()}, TypeError),
        ({"exceptions": (TransientError, "x")}, TypeError),
        ({"exceptions": (int,)}, TypeError),
    ],
)
def test_invalid_configuration_rejected(kwargs, exc_type):
    with pytest.raises(exc_type):
        retry(**kwargs)
