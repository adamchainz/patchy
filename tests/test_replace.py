from __future__ import annotations

import sys
from textwrap import dedent

import pytest

import patchy.api


def test_replace():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.replace(
        sample,
        """\
        def sample() -> int:
            return 1
        """,
        """\
        def sample() -> int:
            return 42
        """,
    )

    assert sample() == 42


def test_replace_only_cares_about_ast():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.replace(
        sample, "def sample() -> int: return 1", "def sample() -> int: return 42"
    )

    assert sample() == 42


def test_replace_twice():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.replace(
        sample, "def sample() -> int: return 1", "def sample() -> int: return 2"
    )
    patchy.replace(
        sample, "def sample() -> int: return 2", "def sample() -> int: return 3"
    )

    assert sample() == 3


def test_replace_mutable_default_arg():
    def foo(append: str | None = None, mutable: list[str] = []) -> int:  # noqa: B006
        if append is not None:
            mutable.append(append)
        return len(mutable)

    assert foo() == 0
    assert foo("v1") == 1
    assert foo("v2") == 2
    assert foo(mutable=[]) == 0

    patchy.replace(
        foo,
        """\
        def foo(append: str | None = None, mutable: list[str] = []) -> int:
            if append is not None:
                mutable.append(append)
            return len(mutable)
        """,
        """\
        def foo(append: str | None = None, mutable: list[str] = []) -> int:
            len(mutable)
            if append is not None:
                mutable.append(append)
            return len(mutable)
        """,
    )

    assert foo() == 2
    assert foo("v3") == 3
    assert foo(mutable=[]) == 0


def test_replace_instancemethod():
    class Artist:
        def method(self) -> str:
            return "Chalk"

    assert Artist().method() == "Chalk"

    patchy.replace(
        Artist.method,
        """\
        def method(self) -> str:
            return 'Chalk'
        """,
        """\
        def method(self) -> str:
            return 'Cheese'
        """,
    )

    assert Artist().method() == "Cheese"


def test_replace_unexpected_source():
    def sample() -> int:
        return 2

    assert sample() == 2

    with pytest.raises(ValueError) as excinfo:
        patchy.replace(
            sample,
            """\
            def sample() -> int:
                return 1
            """,
            """\
            def sample() -> int:
                return 42
            """,
        )

    msg = str(excinfo.value)
    assert "The code of 'sample' has changed from expected" in msg
    assert "return 2" in msg
    assert "return 1" in msg


def test_replace_no_expected_source():
    def sample() -> int:
        return 2

    assert sample() == 2

    patchy.replace(
        sample,
        None,
        """\
        def sample() -> int:
            return 42
        """,
    )

    assert sample() == 42


def test_replace_by_path(tmp_path):
    package = tmp_path / "replace_by_path_pkg"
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
        patchy.replace(
            "replace_by_path_pkg.mod.Foo.sample",
            """\
            def sample(self) -> int:
                return 1
            """,
            """\
            def sample(self) -> int:
                return 2
            """,
        )
        from replace_by_path_pkg.mod import Foo
    finally:
        sys.path.pop(0)

    assert Foo().sample() == 2


def test_replace_multiline_string_expected():
    """
    Multi-line strings in the expected source may be exact, or dedented along
    with the code.
    """

    class Artist:
        def method(self) -> str:
            return """
            Chalk"""

        def method2(self) -> str:
            return """
            Chalk"""

    assert Artist().method() == Artist().method2() == "\n            Chalk"

    patchy.replace(
        Artist.method,
        'def method(self) -> str:\n    return """\n            Chalk"""\n',
        "def method(self) -> str:\n    return 'Cheese'\n",
    )
    assert Artist().method() == "Cheese"

    patchy.replace(
        Artist.method2,
        """\
        def method2(self) -> str:
            return \"""
            Chalk\"""
        """,
        "def method2(self) -> str:\n    return 'Cheese'\n",
    )
    assert Artist().method2() == "Cheese"


def test_replace_multiline_string_unindented_mismatch():
    class Artist:
        def method(self) -> str:
            return """
Chalk"""

    assert Artist().method() == "\nChalk"

    with pytest.raises(ValueError, match="has changed from expected"):
        patchy.replace(
            Artist.method,
            "def method(self) -> str:\n    return 'Chalk'\n",
            "def method(self) -> str:\n    return 'Cheese'\n",
        )


def test_replace_mismatch_after_patch():
    def sample() -> int:
        return 1

    assert sample() == 1

    patchy.patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1
        +    return 2
        """,
    )

    with pytest.raises(ValueError, match="has changed from expected"):
        patchy.replace(
            sample,
            "def sample() -> int:\n    return 1\n",
            "def sample() -> int:\n    return 3\n",
        )

    assert sample() == 2
