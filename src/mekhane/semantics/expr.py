"""The expression language of rates and conditions (semantics section 5).

Parsed here, by hand. Nothing in this module calls ``eval``, ``exec`` or ``ast`` on diagram content.

Precedence, lowest first: ``or``; ``and``; ``not``; comparison; ``+ -``; ``* / %``; unary ``-``.

Filters (semantics 16.5) add two forms, ``@name`` and text literals in single quotes. The parser
accepts them anywhere; `mekhane.semantics.compile` rejects them outside a filter and checks how text
is used.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final

from mekhane.semantics.draw import uniform


class ExprSyntaxError(ValueError):
    """The text is not an expression. ``position`` is the offset of the problem."""

    def __init__(self, message: str, position: int) -> None:
        self.position = position
        super().__init__(f"{message} (at character {position + 1})")


# --- AST --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Num:
    value: int


@dataclass(frozen=True)
class Param:
    name: str


@dataclass(frozen=True)
class Ref:
    """A pool total, a pool's amount of one type (``p.wood``), or a register value."""

    name: str
    type: str | None = None


@dataclass(frozen=True)
class Neg:
    operand: Expr


@dataclass(frozen=True)
class Not:
    operand: Expr


@dataclass(frozen=True)
class Binary:
    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Call:
    func: str
    args: tuple[Expr, ...]


@dataclass(frozen=True)
class All:
    """``all``: everything available at the origin. Valid only as an entire rate."""


@dataclass(frozen=True)
class Attr:
    """``@name``: an attribute of the item a filter is considering (semantics 16.5)."""

    name: str


@dataclass(frozen=True)
class Text:
    """A text literal in single quotes. Valid only in a filter."""

    value: str


@dataclass(frozen=True)
class Pos:
    """The position of an enum attribute's value in its declared values. Never parsed: the compiler
    puts it in place of an enum attribute that is ordered against a literal (Q21)."""

    name: str
    values: tuple[str, ...]


Expr = Num | Param | Ref | Neg | Not | Binary | Call | All | Attr | Text | Pos

FUNCTIONS: Final[dict[str, int]] = {
    "min": 2,
    "max": 2,
    "abs": 1,
    "dice": 1,
    "range": 2,
    "every": 2,
}
RANDOM_FUNCTIONS: Final = ("dice", "range")
RATE_ONLY_FUNCTIONS: Final = ("dice", "range", "every")
COMPARISONS: Final = ("<", "<=", ">", ">=", "==", "!=")
KEYWORDS: Final = ("and", "or", "not", "all")
ORDERINGS: Final = ("<", "<=", ">", ">=")
TEXT_MAX: Final = 200

# --- tokeniser -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Token:
    kind: str  # "int", "name", "param", "attr", "text", "op", "end"
    text: str
    pos: int


_TWO_CHAR_OPS: Final = ("<=", ">=", "==", "!=")
_ONE_CHAR_OPS: Final = "+-*/%(),.<>"


def _tokenise(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\n\r":
            i += 1
        elif "0" <= ch <= "9":
            j = i
            while j < n and "0" <= text[j] <= "9":
                j += 1
            tokens.append(_Token("int", text[i:j], i))
            i = j
        elif ch == "_" or "a" <= ch <= "z":
            j = i
            while j < n and (text[j] == "_" or "a" <= text[j] <= "z" or "0" <= text[j] <= "9"):
                j += 1
            tokens.append(_Token("name", text[i:j], i))
            i = j
        elif ch == "$":
            j = i + 1
            if j >= n or not ("a" <= text[j] <= "z"):
                raise ExprSyntaxError("'$' must be followed by a parameter name", i)
            while j < n and (text[j] == "_" or "a" <= text[j] <= "z" or "0" <= text[j] <= "9"):
                j += 1
            tokens.append(_Token("param", text[i + 1 : j], i))
            i = j
        elif ch == "@":
            j = i + 1
            if j >= n or not ("a" <= text[j] <= "z"):
                raise ExprSyntaxError("'@' must be followed by an attribute name", i)
            while j < n and (text[j] == "_" or "a" <= text[j] <= "z" or "0" <= text[j] <= "9"):
                j += 1
            tokens.append(_Token("attr", text[i + 1 : j], i))
            i = j
        elif ch == "'":
            # SEMANTICS-OPEN: Q21. No escapes: the text runs to the next single quote.
            j = text.find("'", i + 1)
            if j < 0:
                raise ExprSyntaxError("a text literal must end with a single quote", i)
            if j - i - 1 > TEXT_MAX:
                raise ExprSyntaxError(f"a text literal holds at most {TEXT_MAX} characters", i)
            tokens.append(_Token("text", text[i + 1 : j], i))
            i = j + 1
        elif text[i : i + 2] in _TWO_CHAR_OPS:
            tokens.append(_Token("op", text[i : i + 2], i))
            i += 2
        elif ch in _ONE_CHAR_OPS:
            tokens.append(_Token("op", ch, i))
            i += 1
        else:
            raise ExprSyntaxError(f"unexpected character {ch!r}", i)
    tokens.append(_Token("end", "", n))
    return tokens


# --- parser ----------------------------------------------------------------------------------------


class _Parser:
    def __init__(self, text: str) -> None:
        self.tokens = _tokenise(text)
        self.i = 0

    def peek(self) -> _Token:
        return self.tokens[self.i]

    def take(self) -> _Token:
        t = self.tokens[self.i]
        self.i += 1
        return t

    def at_op(self, *ops: str) -> bool:
        t = self.peek()
        return t.kind == "op" and t.text in ops

    def at_word(self, word: str) -> bool:
        t = self.peek()
        return t.kind == "name" and t.text == word

    def expect_op(self, op: str) -> None:
        t = self.take()
        if t.kind != "op" or t.text != op:
            raise ExprSyntaxError(f"expected '{op}'", t.pos)

    def parse(self) -> Expr:
        e = self.parse_or()
        t = self.peek()
        if t.kind != "end":
            raise ExprSyntaxError(f"unexpected {t.text!r}", t.pos)
        return e

    def parse_or(self) -> Expr:
        left = self.parse_and()
        while self.at_word("or"):
            self.take()
            left = Binary("or", left, self.parse_and())
        return left

    def parse_and(self) -> Expr:
        left = self.parse_not()
        while self.at_word("and"):
            self.take()
            left = Binary("and", left, self.parse_not())
        return left

    def parse_not(self) -> Expr:
        if self.at_word("not"):
            self.take()
            return Not(self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self) -> Expr:
        left = self.parse_additive()
        if self.at_op(*COMPARISONS):
            op = self.take().text
            left = Binary(op, left, self.parse_additive())
            if self.at_op(*COMPARISONS):
                # SEMANTICS-OPEN: Q3. Comparisons do not chain.
                raise ExprSyntaxError("comparisons do not chain; use 'and'", self.peek().pos)
        return left

    def parse_additive(self) -> Expr:
        left = self.parse_multiplicative()
        while self.at_op("+", "-"):
            op = self.take().text
            left = Binary(op, left, self.parse_multiplicative())
        return left

    def parse_multiplicative(self) -> Expr:
        left = self.parse_unary()
        while self.at_op("*", "/", "%"):
            op = self.take().text
            left = Binary(op, left, self.parse_unary())
        return left

    def parse_unary(self) -> Expr:
        if self.at_op("-"):
            self.take()
            return Neg(self.parse_unary())
        return self.parse_primary()

    def parse_primary(self) -> Expr:
        t = self.take()
        if t.kind == "int":
            return Num(int(t.text))
        if t.kind == "param":
            return Param(t.text)
        if t.kind == "attr":
            return Attr(t.text)
        if t.kind == "text":
            return Text(t.text)
        if t.kind == "op" and t.text == "(":
            e = self.parse_or()
            self.expect_op(")")
            return e
        if t.kind == "name":
            word = t.text
            if word == "all":
                return All()
            if word in ("and", "or", "not"):
                raise ExprSyntaxError(f"unexpected '{word}'", t.pos)
            if word in FUNCTIONS:
                return self.parse_call(word, t.pos)
            if word.startswith("_"):
                raise ExprSyntaxError(f"'{word}' is not a node id", t.pos)
            if self.at_op("."):
                self.take()
                tt = self.take()
                if tt.kind != "name" or tt.text in KEYWORDS or tt.text in FUNCTIONS:
                    raise ExprSyntaxError("expected a resource type after '.'", tt.pos)
                return Ref(word, tt.text)
            return Ref(word)
        raise ExprSyntaxError(
            "expected a number, a name or '('" if t.text else "unexpected end", t.pos
        )

    def parse_call(self, func: str, pos: int) -> Expr:
        if not self.at_op("("):
            raise ExprSyntaxError(f"'{func}' must be called, as in {func}(...)", pos)
        self.take()
        args: list[Expr] = []
        if not self.at_op(")"):
            args.append(self.parse_or())
            while self.at_op(","):
                self.take()
                args.append(self.parse_or())
        self.expect_op(")")
        if len(args) != FUNCTIONS[func]:
            raise ExprSyntaxError(
                f"'{func}' takes {FUNCTIONS[func]} argument(s), not {len(args)}", pos
            )
        return Call(func, tuple(args))


def parse(text: str) -> Expr:
    """Parse an expression. Raises `ExprSyntaxError`."""
    return _Parser(text).parse()


# --- static analysis -------------------------------------------------------------------------------


def walk(e: Expr) -> list[Expr]:
    """Every sub-expression, in a fixed pre-order."""
    out: list[Expr] = [e]
    if isinstance(e, Neg | Not):
        out.extend(walk(e.operand))
    elif isinstance(e, Binary):
        out.extend(walk(e.left))
        out.extend(walk(e.right))
    elif isinstance(e, Call):
        for a in e.args:
            out.extend(walk(a))
    return out


def refs(e: Expr) -> list[Ref]:
    return [x for x in walk(e) if isinstance(x, Ref)]


def params(e: Expr) -> list[Param]:
    return [x for x in walk(e) if isinstance(x, Param)]


def calls(e: Expr, names: tuple[str, ...]) -> list[Call]:
    return [x for x in walk(e) if isinstance(x, Call) and x.func in names]


def contains_all(e: Expr) -> bool:
    return any(isinstance(x, All) for x in walk(e))


def attrs(e: Expr) -> list[Attr]:
    return [x for x in walk(e) if isinstance(x, Attr)]


def texts(e: Expr) -> list[Text]:
    return [x for x in walk(e) if isinstance(x, Text)]


def can_fault(e: Expr) -> bool:
    """Could evaluating this expression raise a fault? Only division and the rate-only calls can."""
    return any(
        (isinstance(x, Binary) and x.op in ("/", "%"))
        or (isinstance(x, Call) and x.func in RATE_ONLY_FUNCTIONS)
        for x in walk(e)
    )


def rewrite(e: Expr, change: Callable[[Expr], Expr]) -> Expr:
    """Rebuild an expression bottom-up, passing every node through ``change``."""
    if isinstance(e, Neg):
        return change(Neg(rewrite(e.operand, change)))
    if isinstance(e, Not):
        return change(Not(rewrite(e.operand, change)))
    if isinstance(e, Binary):
        return change(Binary(e.op, rewrite(e.left, change), rewrite(e.right, change)))
    if isinstance(e, Call):
        return change(Call(e.func, tuple(rewrite(a, change) for a in e.args)))
    return change(e)


# --- evaluation ------------------------------------------------------------------------------------


@dataclass
class Env:
    """What an expression can read. ``faults`` collects the messages of faults met (Q4, Q5)."""

    amounts: Mapping[str, Mapping[str, int]]
    registers: Mapping[str, int]
    params: Mapping[str, int]
    step: int
    seed: int
    faults: list[str] = field(default_factory=list)
    # The attributes of the item a filter is considering (semantics 16.5); None anywhere else.
    item: Mapping[str, int | str] | None = None


def evaluate(e: Expr, env: Env, draw_key: str = "") -> int:
    """Evaluate an integer expression. ``All`` must be handled by the caller.

    A fault (division by zero, a bad ``dice`` or ``range`` or ``every``) gives 0 for that operation and
    appends a message to ``env.faults``; evaluation carries on.
    """
    return _Evaluator(env, draw_key).eval(e)


class _Evaluator:
    def __init__(self, env: Env, draw_key: str) -> None:
        self.env = env
        self.key = draw_key
        self.binary: dict[str, Callable[[int, int], int]] = {
            "+": lambda a, b: a + b,
            "-": lambda a, b: a - b,
            "*": lambda a, b: a * b,
            "<": lambda a, b: int(a < b),
            "<=": lambda a, b: int(a <= b),
            ">": lambda a, b: int(a > b),
            ">=": lambda a, b: int(a >= b),
        }

    def fault(self, message: str) -> int:
        self.env.faults.append(message)
        return 0

    def eval(self, e: Expr) -> int:
        if isinstance(e, Num):
            return e.value
        if isinstance(e, Param):
            return self.env.params[e.name]
        if isinstance(e, Ref):
            if e.name in self.env.registers:
                return self.env.registers[e.name]
            held = self.env.amounts.get(e.name, {})
            if e.type is None:
                return sum(held.values())
            return held.get(e.type, 0)
        if isinstance(e, Neg):
            return -self.eval(e.operand)
        if isinstance(e, Not):
            # SEMANTICS-OPEN: Q3
            return int(self.eval(e.operand) == 0)
        if isinstance(e, Binary):
            return self.eval_binary(e)
        if isinstance(e, Call):
            return self.eval_call(e)
        if isinstance(e, Attr):
            value = self.value(e)
            assert isinstance(value, int), (
                "the compiler lets only int attributes be read as numbers"
            )
            return value
        if isinstance(e, Pos):
            assert self.env.item is not None, "'@' is rejected outside a filter at compile"
            return e.values.index(str(self.env.item[e.name]))
        if isinstance(e, Text):
            raise ValueError("text is valid only in an equality inside a filter")
        raise ValueError("'all' is valid only as an entire rate")

    def value(self, e: Expr) -> int | str:
        """An operand of ``==`` or ``!=``, which is the one place text may stand (Q21)."""
        if isinstance(e, Text):
            return e.value
        if isinstance(e, Attr):
            assert self.env.item is not None, "'@' is rejected outside a filter at compile"
            return self.env.item[e.name]
        return self.eval(e)

    def eval_binary(self, e: Binary) -> int:
        # SEMANTICS-OPEN: Q3. 'and' and 'or' give 1 or 0 and short-circuit.
        if e.op == "and":
            return int(self.eval(e.left) != 0 and self.eval(e.right) != 0)
        if e.op == "or":
            return int(self.eval(e.left) != 0 or self.eval(e.right) != 0)
        if e.op in ("==", "!="):
            same = self.value(e.left) == self.value(e.right)
            return int(same if e.op == "==" else not same)
        a = self.eval(e.left)
        b = self.eval(e.right)
        if e.op in ("/", "%"):
            if b == 0:
                # SEMANTICS-OPEN: Q4
                return self.fault("division by zero")
            return a // b if e.op == "/" else a % b
        return self.binary[e.op](a, b)

    def eval_call(self, e: Call) -> int:
        f = e.func
        if f == "every":
            n = self.eval(e.args[0])
            if n < 1:
                # SEMANTICS-OPEN: Q5
                return self.fault("every(n, x) needs n >= 1")
            return self.eval(e.args[1]) if self.env.step % n == 0 else 0
        args = [self.eval(a) for a in e.args]
        if f == "min":
            return min(args[0], args[1])
        if f == "max":
            return max(args[0], args[1])
        if f == "abs":
            return abs(args[0])
        if f == "dice":
            if args[0] < 1:
                # SEMANTICS-OPEN: Q5
                return self.fault("dice(n) needs n >= 1")
            return uniform(self.env.seed, self.env.step, self.key, 0, 1, args[0])
        if f == "range":
            if args[1] < args[0]:
                # SEMANTICS-OPEN: Q5
                return self.fault("range(a, b) needs a <= b")
            return uniform(self.env.seed, self.env.step, self.key, 0, args[0], args[1])
        raise ValueError(f"unknown function '{f}'")
