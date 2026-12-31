from __future__ import annotations

import asyncio
import inspect
import sys
from textwrap import dedent

import pytest

import patchy.api


def test_context_manager():
    def sample() -> int:
        return 1234

    patch_text = """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 1234
        +    return 5678
        """

    assert sample() == 1234
    with patchy.temp_patch(sample, patch_text):
        assert sample() == 5678
    assert sample() == 1234


def test_decorator():
    def sample() -> int:
        return 3456

    patch_text = """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 3456
        +    return 7890
        """

    @patchy.temp_patch(sample, patch_text)
    def decorated() -> int:
        assert sample() == 7890
        return 42

    assert sample() == 3456
    assert decorated() == 42
    assert sample() == 3456


def test_decorator_async():
    def sample() -> int:
        return 3456

    patch_text = """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 3456
        +    return 7890
        """

    @patchy.temp_patch(sample, patch_text)
    async def decorated() -> int:
        assert sample() == 7890
        await asyncio.sleep(0)
        assert sample() == 7890
        return 42

    assert inspect.iscoroutinefunction(decorated)
    assert sample() == 3456
    coro = decorated()
    assert sample() == 3456
    assert asyncio.run(coro) == 42
    assert sample() == 3456


def test_patch_by_path(tmp_path):
    package = tmp_path / "tmp_by_path_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "mod.py").write_text(
        dedent(
            """\
        class Foo(object):
            def sample(self):
                return 1
        """
        )
    )
    patch_text = """\
        @@ -2,1 +2,1 @@
        -    return 1
        +    return 2
        """

    sys.path.insert(0, str(tmp_path))
    try:
        with patchy.temp_patch("tmp_by_path_pkg.mod.Foo.sample", patch_text):
            from tmp_by_path_pkg.mod import Foo

            assert Foo().sample() == 2
    finally:
        sys.path.pop(0)

    assert Foo().sample() == 1


def test_decorator_recursive():
    def sample() -> int:
        return 3456

    assert sample() == 3456

    @patchy.temp_patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 3456
        +    return 7890
        """,
    )
    def decorated(depth: int) -> None:
        assert sample() == 7890
        if depth:
            decorated(depth - 1)
        assert sample() == 7890

    decorated(2)
    assert sample() == 3456


def test_decorator_async_concurrent():
    def sample() -> int:
        return 3456

    assert sample() == 3456

    @patchy.temp_patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 3456
        +    return 7890
        """,
    )
    async def decorated(ticks: int) -> int:
        for _ in range(ticks):
            await asyncio.sleep(0)
        return sample()

    async def main() -> list[int]:
        return list(await asyncio.gather(decorated(1), decorated(3), decorated(2)))

    assert asyncio.run(main()) == [7890, 7890, 7890]
    assert sample() == 3456


def test_failed_patch_can_be_retried():
    def sample() -> int:
        return 1234

    temp_patch = patchy.temp_patch(
        sample,
        """\
        @@ -1,2 +1,2 @@
         def sample() -> int:
        -    return 5678
        +    return 9012
        """,
    )

    for _ in range(2):
        with pytest.raises(ValueError, match="Could not apply the patch"), temp_patch:
            pass  # pragma: no cover

    assert sample() == 1234
