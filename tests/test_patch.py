from __future__ import annotations

import inspect
import linecache
import sys
import traceback
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import wraps
from textwrap import dedent

import pytest

import patchy.api

if True:
    import __future__


def test_patch():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 9001
        """,
    )
    assert sample() == 9001


def test_mc_patchface():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.mc_patchface(
        sample,
        """\
        @@ -2,1 +2,1 @@
        -    return 1
        +    return 2
        """,
    )
    assert sample() == 2


def test_patch_simple_no_newline():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -2,1 +2,1 @@
        -    return 1
        +    return 2""",
    )
    assert sample() == 2


def test_patch_invalid():
    """
    We need to balk on empty patches
    """

    def sample() -> int:
        return 1

    bad_patch = """garbage
        """
    with pytest.raises(ValueError) as excinfo:
        patchy.patch(sample, bad_patch)

    msg = str(excinfo.value)
    expected = dedent(
        """\
        Could not apply the patch to 'sample'. The patch does not contain any hunks; it does not appear to be valid unified diff format.

        The code to patch was:
        def sample() -> int:
            return 1

        The patch was:
        garbage
    """
    )
    assert msg == expected
    assert sample() == 1


def test_patch_invalid_hunk():
    """
    We need to balk on patches that fail on application
    """

    def sample() -> int:
        return 1

    bad_patch = """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 2
        +    return 23"""
    with pytest.raises(ValueError) as excinfo:
        patchy.patch(sample, bad_patch)

    msg = str(excinfo.value)
    assert "Hunk #1 failed to apply" in msg
    assert sample() == 1


def test_patch_invalid_hunk_2():
    """
    We need to balk on patches that fail on application
    """

    def sample(x: int) -> int:
        if x == 1:
            print("yes")
        # or
        elif x == 2:
            print("no")
        return 1

    assert sample(1) == 1
    assert sample(2) == 1

    bad_patch = """\
        @@ -1,3 +1,3 @@
         def sample(x: int) -> int:
        -    if x == 1:
        +    if x == 2:
         # or
        @@ -3,3 +3,3 @@
         # or
        -    elif x == 3:
        +    elif x == 4:
                 print("no")
        """
    with pytest.raises(ValueError) as excinfo:
        patchy.patch(sample, bad_patch)

    msg = str(excinfo.value)
    assert "Hunk #2 failed to apply" in msg
    assert sample(0) == 1


def test_patch_already_applied():
    def sample() -> int:
        return 9001

    # This patch has already been applied, going by the source
    patch_text = """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 9001
        """
    with pytest.raises(ValueError) as excinfo:
        patchy.patch(sample, patch_text)

    msg = str(excinfo.value)
    assert (
        "Applying it in reverse succeeds, so it looks like the patch has"
        " already been applied." in msg
    )
    assert sample() == 9001


def test_patch_twice():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 2""",
    )
    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 2
        +    return 3
        """,
    )

    assert sample() == 3


def test_patch_mutable_default_arg():
    def foo(append: str | None = None, mutable: list[str] = []) -> int:  # noqa: B006
        if append is not None:
            mutable.append(append)
        return len(mutable)

    assert foo() == 0
    assert foo("v1") == 1
    assert foo("v2") == 2
    assert foo(mutable=[]) == 0

    def_line = (
        "def foo(append: str | None = None, mutable: list[str] = [])"
        + " -> int:  # noqa: B006"
    )
    patchy.patch(
        foo,
        f"""\
        @@ -1,2 +1,3 @@
         {def_line}
        +    len(mutable)
             if append is not None:
        """,
    )

    assert foo() == 2
    assert foo("v3") == 3
    assert foo(mutable=[]) == 0


def test_patch_instancemethod():
    class Artist:
        def method(self) -> str:
            return "Chalk"

    assert Artist().method() == "Chalk"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,2 +1,2 @@
         def method(self) -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert Artist().method() == "Cheese"


def test_patch_instancemethod_freevars():
    def free_func(v: str) -> str:
        return v + " on toast"

    class Artist:
        def method(self) -> str:
            filling = "Chalk"
            return free_func(filling)

    assert Artist().method() == "Chalk on toast"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,3 +1,3 @@
         def method(self) -> str:
        -    filling = "Chalk"
        +    filling = "Cheese"
             return free_func(filling)
        """,
    )

    assert Artist().method() == "Cheese on toast"


def test_patch_init_module_level(tmp_path):
    """
    Module level classes do not have a freevar for their class name, whilst
    classes defined in a scope do...
    """
    example_py = tmp_path / "patch_init_module_level.py"
    example_py.write_text(
        dedent(
            """\
        class Person(object):
            def __init__(self) -> None:
                self.base_prop = 'yo'


        class Artist(Person):
            def __init__(self) -> None:
                super().__init__()
                self.prop = 'old'
    """
        )
    )

    sys.path.insert(0, str(tmp_path))
    try:
        import patch_init_module_level as mod
    finally:
        sys.path.pop(0)
    Artist = mod.Artist

    patchy.patch(
        Artist.__init__,
        """\
        @@ -1,3 +1,3 @@
         def __init__(self) -> None:
             super().__init__()
        -    self.prop = 'old'
        +    self.prop = 'new'
    """,
    )

    a = Artist()
    assert mod.Artist == Artist
    assert a.base_prop == "yo"
    assert a.prop == "new"


def test_patch_recursive_module_level(tmp_path):
    """
    Module level recursive functions do not have a freevar for their name,
    whilst functions defined in a scope do...
    """
    example_py = tmp_path / "patch_recursive_module_level.py"
    example_py.write_text(
        dedent(
            """\
        def factorial(n):
            if n == 1:
                return 1
            else:
                return n * factorial(n-1)
    """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        import patch_recursive_module_level as mod
    finally:
        sys.path.pop(0)
    factorial = mod.factorial

    assert factorial(10) == 3628800

    patchy.patch(
        factorial,
        """\
        @@ -2,4 +2,4 @@
        -    if n == 1:
        -        return 1
        -    else:
        -        return n * factorial(n-1)
        +   if n <= 1:
        +       return n
        +   else:
        +       return factorial(n-1) + factorial(n-2)
    """,
    )

    assert factorial(10) == 55
    assert factorial == mod.factorial


def test_patch_init_super_new():
    class Person:
        def __init__(self) -> None:
            self.base_prop = "yo"

    class Artist(Person):
        def __init__(self) -> None:
            super().__init__()
            self.prop = "old"

    assert Artist().prop == "old"

    patchy.patch(
        Artist.__init__,
        """\
        @@ -1,3 +1,3 @@
         def __init__(self) -> None:
             super().__init__()
        -    self.prop = "old"
        +    self.prop = "new"
        """,
    )

    a = Artist()
    assert a.base_prop == "yo"
    assert a.prop == "new"


def test_patch_freevars():
    def free_func(v: str) -> str:
        return v + " on toast"

    def sample() -> str:
        filling = "Chalk"
        return free_func(filling)

    assert sample() == "Chalk on toast"

    patchy.patch(
        sample,
        """\
        @@ -1,3 +1,3 @@
         def sample() -> str:
        -    filling = "Chalk"
        +    filling = "Cheese"
             return free_func(filling)
        """,
    )

    assert sample() == "Cheese on toast"


def test_patch_freevars_order():
    def tastes_good(v: str) -> str:
        return v + " tastes good"

    def tastes_bad(v: str) -> str:
        return v + " tastes bad"

    def sample() -> str:
        return ", ".join([tastes_good("Cheese"), tastes_bad("Chalk")])

    assert sample() == "Cheese tastes good, Chalk tastes bad"

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> str:
        -    return ", ".join([tastes_good("Cheese"), tastes_bad("Chalk")])
        +    return ", ".join([tastes_bad("Chalk"), tastes_good("Cheese")])
        """,
    )

    assert sample() == "Chalk tastes bad, Cheese tastes good"


def test_patch_freevars_remove():
    def tastes_good(v: str) -> str:
        return v + " tastes good"

    def tastes_bad(v: str) -> str:
        return v + " tastes bad"

    def sample() -> str:
        return ", ".join([tastes_bad("Chalk"), tastes_good("Cheese")])

    assert sample() == "Chalk tastes bad, Cheese tastes good"

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> str:
        -    return ", ".join([tastes_bad("Chalk"), tastes_good("Cheese")])
        +    return ", ".join([tastes_good("Cheese")])
        """,
    )

    assert sample() == "Cheese tastes good"


def test_patch_freevars_unbound():
    def make_func(bind: bool) -> Callable[[bool], None]:
        if bind:
            val = 1

        def sample(use_val: bool) -> None:
            if use_val:
                _ = val
            x = 2
            del x

        return sample

    bound = make_func(True)
    unbound = make_func(False)
    bound(True)
    unbound(False)

    patchy.patch(
        unbound,
        """\
        @@ -4,2 +4,2 @@
        -    x = 2
        +    x = 3
             del x
        """,
    )

    unbound(False)


def test_patch_freevars_line_numbers():
    val = 1

    def sample() -> None:
        _ = val
        x = 2
        del x

    sample()

    patchy.patch(
        sample,
        """\
        @@ -3,2 +3,2 @@
        -    x = 2
        +    x = 3
             del x
        """,
    )

    sample()
    lines = [line for _, _, line in sample.__code__.co_lines() if line is not None]
    assert lines == sorted(lines)


def test_patch_freevars_nested():
    def free_func(v: str) -> str:
        return v + " on toast"

    def sample() -> Callable[[], str]:
        filling = "Chalk"

        def _inner_func() -> str:
            return free_func(filling)

        return _inner_func

    assert sample()() == "Chalk on toast"

    patchy.patch(
        sample,
        """\
        @@ -1,4 +1,4 @@
         def sample() -> Callable[[], str]:
        -    filling = "Chalk"
        +    filling = "Cheese"

             def _inner_func():
        """,
    )

    assert sample()() == "Cheese on toast"


@pytest.mark.xfail(raises=NameError)
def test_patch_freevars_re_close():
    def nasty_filling() -> str:
        return "Chalk"

    def nice_filling() -> str:
        return "Cheese"

    def sample() -> str:
        filling = nasty_filling()
        return filling + " on toast"

    assert nasty_filling() == "Chalk"
    assert nice_filling() == "Cheese"
    assert sample() == "Chalk on toast"

    patchy.patch(
        sample,
        """\
        @@ -1,3 +1,3 @@
         def sample() -> str:
        -    filling = nasty_filling()
        +    filling = nice_filling()
             return filling + ' on toast'
        """,
    )

    assert sample() == "Cheese on toast"


def test_patch_instancemethod_twice():
    class Artist:
        def method(self) -> str:
            return "Chalk"

    assert Artist().method() == "Chalk"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,2 +1,2 @@
         def method(self) -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    patchy.patch(
        Artist.method,
        """\
        @@ -1,2 +1,2 @@
         def method(self) -> str:
        -    return "Cheese"
        +    return "Crackers"
        """,
    )

    assert Artist().method() == "Crackers"


def test_patch_instancemethod_mangled():
    class Artist:
        def __mangled_name(self, v: str) -> str:
            return v + " on toast"

        def method(self) -> str:
            filling = "Chalk"
            return self.__mangled_name(filling)

    assert Artist().method() == "Chalk on toast"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,3 +1,3 @@
         def method(self) -> str:
        -    filling = "Chalk"
        +    filling = "Cheese"
             return self.__mangled_name(filling)
        """,
    )

    assert Artist().method() == "Cheese on toast"


def test_patch_private_mangled_method():
    class Artist:
        def __mangled_name(self, v: str) -> str:
            return v + " on toast"

        def method(self) -> str:
            return self.__mangled_name("Chalk")

    assert Artist().method() == "Chalk on toast"

    patchy.patch(
        Artist._Artist__mangled_name,  # type: ignore [attr-defined]
        """\
        @@ -1,2 +1,2 @@
         def __mangled_name(self, v: str) -> str:
        -    return v + " on toast"
        +    return v + " on crackers"
        """,
    )

    assert Artist().method() == "Chalk on crackers"


def test_patch_private_mangled_method_leading_underscore_class():
    class _Artist:
        def __mangled_name(self, v: str) -> str:
            return v + " on toast"

        def method(self) -> str:
            return self.__mangled_name("Chalk")

    assert _Artist().method() == "Chalk on toast"

    patchy.patch(
        _Artist._Artist__mangled_name,  # type: ignore [attr-defined]
        """\
        @@ -1,2 +1,2 @@
         def __mangled_name(self, v: str) -> str:
        -    return v + " on toast"
        +    return v + " on crackers"
        """,
    )

    assert _Artist().method() == "Chalk on crackers"


def test_patch_private_mangled_method_underscore_only_class():
    class _:
        def __mangled_name(self, v: str) -> str:
            return v + " on toast"

        def method(self) -> str:
            return self.__mangled_name("Chalk")

    assert _().method() == "Chalk on toast"

    patchy.patch(
        _.__mangled_name,
        """\
        @@ -1,2 +1,2 @@
         def __mangled_name(self, v: str) -> str:
        -    return v + " on toast"
        +    return v + " on crackers"
        """,
    )

    assert _().method() == "Chalk on crackers"


def test_patch_nested_function_in_method_mangled():
    class Artist:
        def __init__(self) -> None:
            self.__medium = "Chalk"

        def make_getter(self) -> Callable[[], str]:
            def getter() -> str:
                return self.__medium + " on toast"

            return getter

    getter = Artist().make_getter()
    assert getter() == "Chalk on toast"

    patchy.patch(
        getter,
        """\
        @@ -1,2 +1,2 @@
         def getter() -> str:
        -    return self.__medium + " on toast"
        +    return self.__medium + " on crackers"
        """,
    )

    assert getter() == "Chalk on crackers"


def test_patch_instancemethod_mangled_freevars():
    def _Artist__mangled_name(v: str) -> str:
        return v + " on "

    def plain_name(v: str) -> str:
        return v + "toast"

    class Artist:
        def method(self) -> str:
            filling = "Chalk"
            return plain_name(
                __mangled_name(filling)  # type: ignore [name-defined]  # noqa: F821
            )

    assert Artist().method() == "Chalk on toast"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,3 +1,3 @@
         def method(self) -> str:
        -    filling = "Chalk"
        +    filling = "Cheese"
             return plain_name(__mangled_name(filling))  # noqa: F821
        """,
    )

    assert Artist().method() == "Cheese on toast"


def test_patch_instancemethod_mangled_tabs(tmp_path):
    (tmp_path / "tabs_mangled.py").write_text(
        dedent(
            """\
        class Artist:
        \tdef __mangled_name(self, v: str) -> str:
        \t\treturn v + ' on toast'

        \tdef method(self) -> str:
        \t\tfilling = 'Chalk'
        \t\treturn self.__mangled_name(filling)
    """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        from tabs_mangled import Artist
    finally:
        sys.path.pop(0)

    patchy.patch(
        Artist.method,
        """\
        @@ -1,3 +1,3 @@
         def method(self) -> str:
        -\tfilling = 'Chalk'
        +\tfilling = 'Cheese'
        \treturn __mangled_name(filling)
        """,
    )

    assert Artist().method() == "Cheese on toast"


def test_patch_init():
    class Artist:
        def __init__(self) -> None:
            self.prop = "old"

    assert Artist().prop == "old"

    patchy.patch(
        Artist.__init__,
        """\
        @@ -1,2 +1,2 @@
         def __init__(self) -> None:
        -    self.prop = "old"
        +    self.prop = "new"
        """,
    )

    a = Artist()
    assert a.prop == "new"


def test_patch_init_change_arg():
    class Artist:
        def __init__(self) -> None:
            self.prop = "old"

    assert Artist().prop == "old"

    patchy.patch(
        Artist.__init__,
        """\
        @@ -1,2 +1,2 @@
        -def __init__(self) -> None:
        -    self.prop = "old"
        +def __init__(self, arg: str) -> None:
        +    self.prop = arg
        """,
    )

    a = Artist("new")  # type: ignore [call-arg]
    assert a.prop == "new"


def test_patch_classmethod():
    class Emotion:
        def __init__(self, name: str) -> None:
            self.name = name

        @classmethod
        def create(cls, name: str) -> Emotion:
            return cls(name)

    assert Emotion.create("alright").name == "alright"

    patchy.patch(
        Emotion.create,
        """\
        @@ -1,3 +1,4 @@
         @classmethod
         def create(cls, name: str) -> Emotion:
        +    name = name.title()
             return cls(name)""",
    )

    assert Emotion.create("Happy").name == "Happy"
    assert Emotion.create("happy").name == "Happy"


def test_patch_classmethod_twice():
    class Emotion:
        def __init__(self, name: str) -> None:
            self.name = name

        @classmethod
        def create(cls, name: str) -> Emotion:
            return cls(name)

    assert Emotion.create("alright").name == "alright"

    patchy.patch(
        Emotion.create,
        """\
        @@ -1,3 +1,4 @@
         @classmethod
         def create(cls, name: str) -> Emotion:
        +    name = name.title()
             return cls(name)""",
    )

    patchy.patch(
        Emotion.create,
        """\
        @@ -1,4 +1,4 @@
         @classmethod
         def create(cls, name: str) -> Emotion:
        -    name = name.title()
        +    name = name.lower()
             return cls(name)""",
    )

    assert Emotion.create("happy").name == "happy"
    assert Emotion.create("Happy").name == "happy"
    assert Emotion.create("HAPPY").name == "happy"


def test_patch_staticmethod():
    class Doge:
        @staticmethod
        def bark() -> str:
            return "Woof"

    assert Doge.bark() == "Woof"

    patchy.patch(
        Doge.bark,
        """\
        @@ -1,3 +1,3 @@
         @staticmethod
         def bark() -> str:
        -    return "Woof"
        +    return "Wow\"""",
    )

    assert Doge.bark() == "Wow"


def test_patch_staticmethod_twice():
    class Doge:
        @staticmethod
        def bark() -> str:
            return "Woof"

    assert Doge.bark() == "Woof"

    patchy.patch(
        Doge.bark,
        """\
        @@ -1,3 +1,3 @@
         @staticmethod
         def bark() -> str:
        -    return "Woof"
        +    return "Wow\"""",
    )

    patchy.patch(
        Doge.bark,
        """\
        @@ -1,3 +1,3 @@
         @staticmethod
         def bark() -> str:
        -    return "Wow"
        +    return "Wowowow\"""",
    )

    assert Doge.bark() == "Wowowow"


def test_patch_property():
    class Artist:
        @property
        def medium(self) -> str:
            return "Chalk"

    assert Artist().medium == "Chalk"
    fget = Artist.medium.fget  # type: ignore [attr-defined]
    assert fget is not None

    patchy.patch(
        fget,
        """\
        @@ -1,3 +1,3 @@
         @property
         def medium(self) -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert Artist().medium == "Cheese"


def test_patch_decorator_not_reexecuted():
    calls = 0

    def register(fn: Callable[[], str]) -> Callable[[], str]:
        nonlocal calls
        calls += 1
        return fn

    @register
    def sample() -> str:
        return "Chalk"

    assert calls == 1
    assert sample() == "Chalk"

    patchy.patch(
        sample,
        """\
        @@ -1,3 +1,3 @@
         @register
         def sample() -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert calls == 1
    assert sample() == "Cheese"


def test_patch_wrapped_decorator():
    def shout(fn: Callable[[], str]) -> Callable[[], str]:
        def wrapper() -> str:
            return fn().upper()

        wrapper.__wrapped__ = fn  # type: ignore [attr-defined]
        return wrapper

    @shout
    def sample() -> str:
        return "Chalk"

    assert sample() == "CHALK"

    patchy.patch(
        sample.__wrapped__,  # type: ignore [attr-defined]
        """\
        @@ -1,3 +1,3 @@
         @shout
         def sample() -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert sample() == "CHEESE"


def test_patch_closure_use_function():
    DEFAULT_MEDIUM = "Chalk"

    def paint(medium: str = DEFAULT_MEDIUM) -> str:
        return medium

    assert paint() == "Chalk"

    patchy.patch(
        paint,
        """\
        @@ -1,2 +1,2 @@
         def paint(medium: str = DEFAULT_MEDIUM) -> str:
        -    return medium
        +    return "Cheese"
        """,
    )

    assert paint() == "Cheese"


def test_patch_closure_use_instancemethod():
    class Artist:
        DEFAULT_MEDIUM = "Chalk"

        def paint(self, medium: str = DEFAULT_MEDIUM) -> str:
            return medium

    assert Artist().paint() == "Chalk"

    patchy.patch(
        Artist.paint,
        """\
        @@ -1,2 +1,2 @@
         def paint(self, medium: str = DEFAULT_MEDIUM) -> str:
        -    return medium
        +    return "Cheese"
        """,
    )

    assert Artist().paint() == "Cheese"


def test_patch_closure_use_instancemethod_super():
    class Artist:
        def paint(self) -> str:
            return "Watercolour"

    class Miniaturist(Artist):
        DEFAULT_SIZE = "Small"

        def paint(self, size: str = DEFAULT_SIZE) -> str:
            return size + " " + super().paint()

    assert Miniaturist().paint() == "Small Watercolour"

    patchy.patch(
        Miniaturist.paint,
        """\
        @@ -1,2 +1,2 @@
         def paint(self, size: str = DEFAULT_SIZE) -> str:
        -    return size + " " + super().paint()
        +    return size + " " + super().paint() + "!"
        """,
    )

    assert Miniaturist().paint() == "Small Watercolour!"


def test_patch_closure_use_kwonly():
    class Artist:
        DEFAULT_MEDIUM = "Chalk"

        def paint(self, *, size: str, medium: str = DEFAULT_MEDIUM) -> str:
            return size + " " + medium

    assert Artist().paint(size="Small") == "Small Chalk"

    patchy.patch(
        Artist.paint,
        """\
        @@ -1,2 +1,2 @@
         def paint(self, *, size: str, medium: str = DEFAULT_MEDIUM) -> str:
        -    return size + " " + medium
        +    return size + " " + medium + "!"
        """,
    )

    assert Artist().paint(size="Small") == "Small Chalk!"


def test_patch_closure_default_value_preserved():
    DEFAULT_MEDIUM = "Chalk"

    def paint(medium: str = DEFAULT_MEDIUM) -> str:
        return medium

    assert paint() == "Chalk"

    patchy.patch(
        paint,
        """\
        @@ -1,2 +1,2 @@
         def paint(medium: str = DEFAULT_MEDIUM) -> str:
        -    return medium
        +    return medium + "!"
        """,
    )

    assert paint() == "Chalk!"
    assert paint("Charcoal") == "Charcoal!"


def test_patch_class_scoped_annotations(tmp_path):
    (tmp_path / "class_scoped_annotations.py").write_text(
        dedent(
            """\
        class Artist:
            Medium = str

            def paint(
                self,
                pos: Medium,
                /,
                arg: Medium,
                *args: Medium,
                kw: Medium = "Chalk",
                **kwargs: Medium,
            ) -> Medium:
                return pos + arg + "".join(args) + kw + "".join(kwargs.values())
        """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        from class_scoped_annotations import Artist
    finally:
        sys.path.pop(0)

    assert Artist().paint("a", "b", "c", kw="d", extra="e") == "abcde"

    patchy.patch(
        Artist.paint,
        """\
        @@ -9,2 +9,2 @@
         ) -> Medium:
        -    return pos + arg + "".join(args) + kw + "".join(kwargs.values())
        +    return (pos + arg + "".join(args) + kw + "".join(kwargs.values())).upper()
        """,
    )

    assert Artist().paint("a", "b", "c", kw="d", extra="e") == "ABCDE"
    assert Artist.paint.__annotations__["return"] is str


def test_patch_future_python(tmp_path):
    (tmp_path / "future_user.py").write_text(
        dedent(
            """\
        from __future__ import annotations


        def sample() -> None:
            pass
    """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        from future_user import sample
    finally:
        sys.path.pop(0)

    assert sample.__code__.co_flags & __future__.annotations.compiler_flag

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,3 @@
         def sample() -> None:
        +    pass
             pass
        """,
    )

    assert sample.__code__.co_flags & __future__.annotations.compiler_flag


def test_patch_future_instancemethod(tmp_path):
    (tmp_path / "future_instancemethod.py").write_text(
        dedent(
            """\
        from __future__ import annotations

        class Sample:
            def meth(self) -> None:
                pass
    """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        from future_instancemethod import Sample
    finally:
        sys.path.pop(0)

    assert Sample.meth.__code__.co_flags & __future__.annotations.compiler_flag

    patchy.patch(
        Sample.meth,
        """\
        @@ -1,2 +1,3 @@
         def meth(self) -> None:
        +    pass
             pass
        """,
    )

    assert Sample.meth.__code__.co_flags & __future__.annotations.compiler_flag


def test_patch_nonlocal_fails():
    variab = 20  # noqa: F841

    def get_function() -> Callable[[], int]:
        variab = 15

        def sample() -> int:
            nonlocal variab
            multiple = 3
            return variab * multiple

        return sample

    sample = get_function()

    assert sample() == 15 * 3

    patchy.patch(
        sample,
        """\
        @@ -2,3 +2,3 @@
             nonlocal variab  # noqa: F824
        -    multiple = 3
        +    multiple = 4
        """,
    )

    assert sample() == 15 * 4


def test_patch_by_path(tmp_path):
    package = tmp_path / "patch_by_path_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "mod.py").write_text(
        dedent(
            """\
        class Foo:
            def sample(self) -> int:
                return 1
        """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        patchy.patch(
            "patch_by_path_pkg.mod.Foo.sample",
            """\
            @@ -2,1 +2,1 @@
            -    return 1
            +    return 2
            """,
        )
        from patch_by_path_pkg.mod import Foo
    finally:
        sys.path.pop(0)

    assert Foo().sample() == 2


def test_patch_by_path_already_imported(tmp_path):
    package = tmp_path / "patch_by_path_pkg2"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "mod.py").write_text(
        dedent(
            """\
        class Foo:
            def sample(self) -> int:
                return 1
        """
        )
    )
    sys.path.insert(0, str(tmp_path))
    try:
        from patch_by_path_pkg2.mod import Foo

        assert Foo().sample() == 1
        patchy.patch(
            "patch_by_path_pkg2.mod.Foo.sample",
            """\
            @@ -2,1 +2,1 @@
            -    return 1
            +    return 2
            """,
        )
    finally:
        sys.path.pop(0)

    assert Foo().sample() == 2


def test_linecache():
    """Patched source is stored in linecache under a virtual filename, and
    unpatching updates it."""

    def sample() -> int:
        return 1

    patch = """\
    @@ -1,2 +1,2 @@
     def sample() -> int:
    -    return 1
    +    return 9001
    """

    assert sample() == 1

    patchy.patch(sample, patch)

    filename = sample.__code__.co_filename
    assert filename == f"<patchy: {__name__}.test_linecache.<locals>.sample>"
    assert sample.__code__.co_firstlineno == 1

    line = linecache.getline(filename, 2)
    assert line == "    return 9001\n"

    patchy.unpatch(sample, patch)

    line = linecache.getline(filename, 2)
    assert line == "    return 1\n"


def test_linecache_two_functions():
    """Patched source is stored in linecache for all patched functions."""

    def sample() -> int:
        return 1

    def sample2() -> int:
        return 1

    assert sample() == 1
    assert sample2() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 9001
        """,
    )

    patchy.patch(
        sample2,
        """\
        @@ -1,2 +1,2 @@
         def sample2() -> int:
        -    return 1
        +    return 9002
        """,
    )

    assert sample.__code__.co_filename != sample2.__code__.co_filename

    line1 = linecache.getline(sample.__code__.co_filename, 2)
    assert line1 == "    return 9001\n"

    line2 = linecache.getline(sample2.__code__.co_filename, 2)
    assert line2 == "    return 9002\n"


def test_linecache_survives_checkcache():
    """The stored entry is not dropped by linecache.checkcache(), which tools
    like pdb call."""

    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 9001
        """,
    )

    linecache.checkcache()

    line = linecache.getline(sample.__code__.co_filename, 2)
    assert line == "    return 9001\n"


def test_inspect_getsource():
    """
    Using inspect to get a patched function's source returns the new source,
    via linecache.
    """

    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 9001
        """,
    )

    lines, lnum = inspect.getsourcelines(sample)

    assert lines == [
        "def sample() -> int:\n",
        "    return 9001\n",
    ]
    assert lnum == 1


def test_traceback_shows_patched_source():
    """Tracebacks from patched functions show the patched source line."""

    def sample() -> None:
        raise ValueError("original")

    with pytest.raises(ValueError, match="original"):
        sample()

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> None:
        -    raise ValueError("original")
        +    raise ValueError("patched")
        """,
    )

    try:
        sample()
    except ValueError:
        formatted = traceback.format_exc()

    assert 'raise ValueError("patched")' in formatted


def test_patch_wraps_decorator():
    """The wrapped function is patched, and its decorators still apply."""

    def shout(fn: Callable[..., str]) -> Callable[..., str]:
        @wraps(fn)
        def wrapper(*args: str, **kwargs: str) -> str:
            return fn(*args, **kwargs).upper()

        return wrapper

    suffix = "!"

    @shout
    @shout
    def sample(filling: str = "Chalk") -> str:
        return filling + suffix

    assert sample() == "CHALK!"

    patch_text = """\
        @@ -3,2 +3,2 @@
         def sample(filling: str = "Chalk") -> str:
        -    return filling + suffix
        +    return filling + " on toast" + suffix
        """
    patchy.patch(sample, patch_text)

    assert sample() == "CHALK ON TOAST!"
    assert sample("Cheese") == "CHEESE ON TOAST!"

    patchy.unpatch(sample, patch_text)

    assert sample() == "CHALK!"


def test_patch_wraps_decorator_method():
    def shout(fn: Callable[..., str]) -> Callable[..., str]:
        @wraps(fn)
        def wrapper(*args: object) -> str:
            return fn(*args).upper()

        return wrapper

    class Artist:
        @shout
        def method(self) -> str:
            return "Chalk"

    artist = Artist()
    assert artist.method() == "CHALK"

    patchy.patch(
        artist.method,
        """\
        @@ -2,2 +2,2 @@
         def method(self) -> str:
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert artist.method() == "CHEESE"


def test_patch_contextmanager():
    """The decorator's wrapper lives in a module with different globals."""

    @contextmanager
    def sample() -> Generator[str]:
        yield __name__

    with sample() as value:
        assert value == __name__

    patchy.patch(
        sample,
        """\
        @@ -2,2 +2,2 @@
         def sample() -> Generator[str]:
        -    yield __name__
        +    yield __name__ + "!"
        """,
    )

    with sample() as value:
        assert value == __name__ + "!"


def test_linecache_same_qualname():
    """Functions sharing a qualified name get separate linecache entries."""

    def make_sample() -> Callable[[], int]:
        def sample() -> int:
            return 1

        return sample

    def make_patch(value: int) -> str:
        return dedent(
            f"""\
            @@ -1,2 +1,2 @@
             def sample() -> int:
            -    return 1
            +    return {value}
            """
        )

    sample1 = make_sample()
    sample2 = make_sample()
    sample3 = make_sample()
    assert sample1() == 1

    patchy.patch(sample1, make_patch(9001))
    patchy.patch(sample2, make_patch(9002))
    patchy.patch(sample3, make_patch(9003))

    base = f"{__name__}.test_linecache_same_qualname.<locals>.make_sample.<locals>"
    assert sample1.__code__.co_filename == f"<patchy: {base}.sample>"
    assert sample2.__code__.co_filename == f"<patchy: {base}.sample #2>"
    assert sample3.__code__.co_filename == f"<patchy: {base}.sample #3>"
    assert "return 9001" in inspect.getsource(sample1)
    assert "return 9002" in inspect.getsource(sample2)
    assert "return 9003" in inspect.getsource(sample3)

    # Filenames are stable across further changes
    patchy.unpatch(sample2, make_patch(9002))
    assert sample2.__code__.co_filename == f"<patchy: {base}.sample #2>"
    assert "return 1\n" in inspect.getsource(sample2)
    assert sample2() == 1


def test_patch_multiline_strings():
    """The contents of multi-line strings are not dedented."""

    class Artist:
        def method(self, name: str) -> tuple[str, ...]:
            """
            Docstring
            """
            plain = """
            plain
        less
none
            """
            formatted = f"""
            {name + f"{name}"}
            """
            concatenated = (
                "a"
                "b"
            )  # fmt: skip
            # Comment
            return plain, formatted, concatenated, "Chalk"

    before = Artist().method("x")
    assert before[-1] == "Chalk"

    patch_text = """\
        @@ -1,4 +1,4 @@
         def method(self, name: str) -> tuple[str, ...]:
             \"""
        -    Docstring
        +    New docstring
             \"""
        @@ -13,6 +13,6 @@
             concatenated = (
                 "a"
                 "b"
             )  # fmt: skip
             # Comment
        -    return plain, formatted, concatenated, "Chalk"
        +    return plain, formatted, concatenated, "Cheese"
        """
    patchy.patch(Artist.method, patch_text)
    assert Artist().method("x") == (*before[:-1], "Cheese")

    patchy.unpatch(Artist.method, patch_text)
    assert Artist().method("x") == before


def test_patch_inside_multiline_string():
    class Greeter:
        def greet(self) -> str:
            return """
            Hello
            """

    assert Greeter().greet() == "\n            Hello\n            "

    patchy.patch(
        Greeter.greet,
        """\
        @@ -2,2 +2,2 @@
             return \"""
        -            Hello
        +            Goodbye
        """,
    )

    assert Greeter().greet() == "\n            Goodbye\n            "


def test_patch_docstring_trailing_comment():
    """Docstrings are dedented even when followed by a comment."""

    class Artist:
        def method(self) -> str:
            """
            Docstring
            """  # comment
            return "Chalk"

    assert Artist().method() == "Chalk"

    patchy.patch(
        Artist.method,
        """\
        @@ -1,5 +1,5 @@
         def method(self) -> str:
             \"""
             Docstring
             \"""  # comment
        -    return "Chalk"
        +    return "Cheese"
        """,
    )

    assert Artist().method() == "Cheese"
