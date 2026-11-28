"""The expression language (semantics section 5, Q3 to Q5). Values worked out by hand."""

from __future__ import annotations

import pytest

from mekhane.semantics import expr as ex


def value(text: str, step: int = 0, **amounts: int) -> tuple[int, list[str]]:
    env = ex.Env(
        amounts={k: {"_": v} for k, v in amounts.items()} | {"m": {"wood": 3, "stone": 4}},
        registers={"r": 5},
        params={"k": 2},
        step=step,
        seed=7,
    )
    return ex.evaluate(ex.parse(text), env, "rate:c"), env.faults


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12", 12),
        ("1 + 2 * 3", 7),
        ("(1 + 2) * 3", 9),
        ("7 / 2", 3),
        ("-7 / 2", -4),  # floor division
        ("7 % 3", 1),
        ("-7 % 3", 2),  # Q4: sign of the divisor
        ("7 % -3", -2),
        ("- - 3", 3),
        ("2 - 3 - 4", -5),  # left associative
        ("2 < 3", 1),
        ("3 <= 2", 0),
        ("2 == 2", 1),
        ("2 != 2", 0),
        ("not 0", 1),
        ("not 5", 0),
        ("1 and 0", 0),
        ("0 or 5", 1),  # Q3: logic gives 1 or 0
        ("not 1 == 2", 1),  # not binds looser than comparison
        ("1 or 0 and 0", 1),  # and binds tighter than or
        ("min(3, 4)", 3),
        ("max(3, 4)", 4),
        ("abs(0 - 2)", 2),
        ("$k * 10", 20),
        ("r + 1", 6),
        ("m", 7),
        ("m.wood", 3),
        ("m.glass", 0),
    ],
)
def test_values(text: str, expected: int) -> None:
    assert value(text) == (expected, [])


def test_pool_total_reads_amounts() -> None:
    assert value("p * 2", p=7) == (14, [])


def test_division_by_zero_gives_zero_and_a_fault() -> None:
    assert value("10 / 0") == (0, ["division by zero"])
    assert value("10 % 0") == (0, ["division by zero"])
    assert value("1 + 10 / 0") == (1, ["division by zero"])


def test_logic_short_circuits() -> None:
    assert value("0 and 1 / 0") == (0, [])
    assert value("1 or 1 / 0") == (1, [])


def test_every() -> None:
    assert value("every(3, 2)", step=0) == (2, [])
    assert value("every(3, 2)", step=3) == (2, [])
    assert value("every(3, 2)", step=4) == (0, [])
    assert value("every(0, 2)") == (0, ["every(n, x) needs n >= 1"])


def test_dice_and_range_stay_in_bounds_and_repeat() -> None:
    for step in range(50):
        d, _ = value("dice(6)", step=step)
        assert 1 <= d <= 6
        assert value("dice(6)", step=step) == (d, [])
        r, _ = value("range(2, 4)", step=step)
        assert 2 <= r <= 4
    assert value("dice(0)") == (0, ["dice(n) needs n >= 1"])
    assert value("range(3, 2)") == (0, ["range(a, b) needs a <= b"])


@pytest.mark.parametrize(
    "text",
    ["", "1 +", "(1", "1 2", "P", "1 < 2 < 3", "min(1)", "dice", "p.", "$", "a && b", "_x", "and"],
)
def test_syntax_errors(text: str) -> None:
    with pytest.raises(ex.ExprSyntaxError):
        ex.parse(text)


def test_all_parses_on_its_own() -> None:
    assert isinstance(ex.parse("all"), ex.All)
    assert ex.contains_all(ex.parse("all + 1"))
