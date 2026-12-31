from __future__ import annotations

import ast
import inspect
import linecache
import tokenize
from collections.abc import Callable
from functools import wraps
from io import StringIO
from pkgutil import resolve_name
from textwrap import dedent
from threading import RLock
from types import CodeType, TracebackType
from typing import Any, TypeVar, cast
from weakref import WeakKeyDictionary, WeakValueDictionary

from unipatch import HunkApplyError, PatchError, apply_patch

from .cache import PatchingCache

if True:
    import __future__

__all__ = ("patch", "mc_patchface", "unpatch", "replace", "temp_patch")


# Public API


def patch(func: Callable[..., Any] | str, patch_text: str) -> None:
    _do_patch(func, patch_text, forwards=True)


mc_patchface = patch


def unpatch(func: Callable[..., Any] | str, patch_text: str) -> None:
    _do_patch(func, patch_text, forwards=False)


def replace(
    func: Callable[..., Any] | str,
    expected_source: str | None,
    new_source: str,
) -> None:
    if isinstance(func, str):
        func = cast(Callable[..., Any], resolve_name(func))
    if expected_source is not None:
        expected_source = dedent(expected_source)
        _assert_ast_equal(func, expected_source)

    new_source = dedent(new_source)
    _set_source(func, new_source)


AnyFunc = TypeVar("AnyFunc", bound=Callable[..., Any])


class temp_patch:
    def __init__(self, func: Callable[..., Any] | str, patch_text: str) -> None:
        self.func = func
        self.patch_text = patch_text
        # Count overlapping uses, such as concurrent calls of a decorated
        # function, to patch only on the first entry and unpatch only on the
        # last exit.
        self._active = 0
        self._lock = RLock()

    def __enter__(self) -> None:
        with self._lock:
            if self._active == 0:
                patch(self.func, self.patch_text)
            self._active += 1

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        with self._lock:
            self._active -= 1
            if self._active == 0:
                unpatch(self.func, self.patch_text)

    def __call__(self, decorable: AnyFunc) -> AnyFunc:
        if inspect.iscoroutinefunction(decorable):

            @wraps(decorable)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with self:
                    return await decorable(*args, **kwargs)

            return cast(AnyFunc, async_wrapper)

        if inspect.isgeneratorfunction(decorable):

            @wraps(decorable)
            def generator_wrapper(*args: Any, **kwargs: Any) -> Any:
                with self:
                    return (yield from decorable(*args, **kwargs))

            return cast(AnyFunc, generator_wrapper)

        if inspect.isasyncgenfunction(decorable):

            @wraps(decorable)
            async def async_generator_wrapper(*args: Any, **kwargs: Any) -> Any:
                # Async generators do not support "yield from", so forward
                # sent values, thrown exceptions, and closing by hand.
                with self:
                    agen = decorable(*args, **kwargs)
                    try:
                        value = await agen.asend(None)
                        while True:
                            try:
                                sent = yield value
                            except GeneratorExit:
                                await agen.aclose()
                                raise
                            except BaseException as exc:
                                value = await agen.athrow(exc)
                            else:
                                value = await agen.asend(sent)
                    except StopAsyncIteration:
                        return

            return cast(AnyFunc, async_generator_wrapper)

        @wraps(decorable)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with self:
                return decorable(*args, **kwargs)

        return cast(AnyFunc, wrapper)


# Gritty internals


def _do_patch(
    func: Callable[..., Any] | str,
    patch_text: str,
    forwards: bool,
) -> None:
    if isinstance(func, str):
        func = cast(Callable[..., Any], resolve_name(func))
    source = _get_source(func)
    patch_text = dedent(patch_text)

    new_source = _apply_patch(source, patch_text, forwards, func.__name__)

    _set_source(func, new_source)


_patching_cache = PatchingCache(maxsize=100)


def _apply_patch(
    source: str,
    patch_text: str,
    forwards: bool,
    name: str,
) -> str:
    # Cached ?
    try:
        return _patching_cache.retrieve(source, patch_text, forwards)
    except KeyError:
        pass

    try:
        new_source = apply_patch(source, patch_text, forwards=forwards)
    except PatchError as exc:
        detail = str(exc)
        if isinstance(exc, HunkApplyError):
            try:
                apply_patch(source, patch_text, forwards=not forwards)
            except PatchError:
                pass
            else:
                if forwards:
                    detail += (
                        " Applying it in reverse succeeds, so it looks like"
                        + " the patch has already been applied."
                    )
                else:
                    detail += (
                        " Applying it forwards succeeds, so it looks like the"
                        + " patch is unreversed and has not been applied yet."
                    )
        msg = "Could not {action} the patch {prep} '{name}'. {detail}".format(
            action=("apply" if forwards else "unapply"),
            prep=("to" if forwards else "from"),
            name=name,
            detail=detail,
        )
        msg += f"\n\nThe code to patch was:\n{source}\nThe patch was:\n{patch_text}"
        raise ValueError(msg) from None

    _patching_cache.store(source, patch_text, forwards, new_source)

    return new_source


def _get_flags_mask() -> int:
    result = 0
    for name in __future__.all_feature_names:
        result |= getattr(__future__, name).compiler_flag
    return result


FEATURE_MASK = _get_flags_mask()


# Stores the source of functions that have had their source changed
_source_map: WeakKeyDictionary[Callable[..., Any], str] = WeakKeyDictionary()


def _get_source(func: Callable[..., Any]) -> str:
    real_func = _get_real_func(func)
    try:
        return _source_map[real_func]
    except KeyError:
        return _dedent_source(inspect.getsource(real_func))


# Tokens that delimit f-strings (Python 3.12+) and t-strings (Python 3.14+).
# On older versions, f-strings are plain STRING tokens.
_STRING_STARTS = {
    getattr(tokenize, name, None) for name in ("FSTRING_START", "TSTRING_START")
} - {None}
_STRING_ENDS = {
    getattr(tokenize, name, None) for name in ("FSTRING_END", "TSTRING_END")
} - {None}


def _dedent_source(source: str) -> str:
    """
    Dedent the source of a function, like textwrap.dedent(), but without
    changing the contents of multi-line strings. The exception is strings that
    are whole statements, normally docstrings, which are still dedented.
    Their values do not affect the function, and patches are likely to include
    their lines as context.
    """
    lines = StringIO(source).readlines()
    margin = lines[0][: -len(lines[0].lstrip(" \t"))]

    # Find the lines that start inside of a string
    string_lines: set[int] = set()
    depth = 0
    start = 0
    # Skip comments and blank lines, so that the neighbours of a string show
    # whether it is a whole statement, even if it has a trailing comment.
    tokens = [
        token
        for token in tokenize.generate_tokens(StringIO(source).readline)
        if token.type not in (tokenize.COMMENT, tokenize.NL)
    ]
    for i, token in enumerate(tokens):
        if token.type in _STRING_STARTS:
            if depth == 0:
                start = token.start[0]
            depth += 1
        elif token.type in _STRING_ENDS:
            depth -= 1
            if depth == 0:
                string_lines.update(range(start + 1, token.end[0] + 1))
        elif token.type == tokenize.STRING:
            is_statement = (
                tokens[i - 1].type
                in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
                and tokens[i + 1].type == tokenize.NEWLINE
            )
            if not is_statement:
                string_lines.update(range(token.start[0] + 1, token.end[0] + 1))

    result = []
    for number, line in enumerate(lines, start=1):
        if number not in string_lines:
            if line.startswith(margin) and not line.isspace():
                line = line.removeprefix(margin)
            else:
                # Blank lines, plus comments, continuation lines, and docstring
                # lines that are indented less than the function.
                line = line.lstrip(" \t")
        result.append(line)
    return "".join(result)


def _class_name(func: Callable[..., Any]) -> str | None:
    parts = func.__qualname__.split(".")
    i = len(parts) - 2
    while i >= 0:
        if parts[i] == "<locals>":
            i -= 2
        else:
            return parts[i]
    return None


def _mangle_name(class_name: str, name: str) -> str:
    if name.startswith("__") and not name.endswith("__"):
        stripped = class_name.lstrip("_")
        if stripped:
            return f"_{stripped}{name}"
    return name


def _set_source(func: Callable[..., Any], func_source: str) -> None:
    # Fetch the actual function we are changing
    func = _get_real_func(func)
    # Figure out any future headers that may be required
    feature_flags = func.__code__.co_flags & FEATURE_MASK
    # Compile with a per-function virtual filename, under which the patched
    # source is stored in linecache below. Line numbers relative to the
    # patched source then match, so tools show the right lines.
    filename = _get_filename(func)

    class_name = _class_name(func)

    def _compile(
        code: str | ast.Module,
        flags: int = 0,
    ) -> CodeType | ast.Module:
        result: CodeType | ast.Module = compile(
            code, filename, "exec", flags=feature_flags | flags, dont_inherit=True
        )
        return result

    def _parse(code: str) -> ast.Module:
        result = _compile(code, flags=ast.PyCF_ONLY_AST)
        assert isinstance(result, ast.Module)
        return result

    def _process_freevars() -> tuple[str, ast.AST, list[str]]:
        """
        Wrap the new function in a __patchy_freevars__ method that provides all
        freevars of the original function.

        Because the new function must use exactly the same freevars as the
        original, also append an unreachable block to the new function to force
        use of those freevars (in the case that the patch drops use of any
        freevars) without evaluating them at runtime:

        def __patchy_freevars__():
            eg_free_var_spam = object()  <- added in wrapper
            eg_free_var_ham = object()   <- added in wrapper

            def patched_func():
                return some_global(eg_free_var_ham)
                if False:                <- appended to new func body
                    eg_free_var_spam
                    eg_free_var_ham

            return patched_func
        """
        _def = "def __patchy_freevars__():"
        fvs = func.__code__.co_freevars
        fv_body = [f"    {fv} = object()" for fv in fvs]
        _ast = _parse(func_source).body[0]
        assert isinstance(_ast, (ast.FunctionDef, ast.AsyncFunctionDef))
        # Strip decorators so they are not re-executed at patch time; only the
        # compiled code object is transplanted onto the original function.
        _ast.decorator_list = []
        _replace_defaults(_ast)
        _strip_annotations(_ast)
        if fvs:
            fv_force_use: ast.stmt = ast.If(
                test=ast.Constant(False),
                body=[ast.Expr(ast.Name(id=fv, ctx=ast.Load())) for fv in fvs],
                orelse=[],
            )
            ast.copy_location(fv_force_use, _ast.body[-1])
            ast.fix_missing_locations(fv_force_use)
            _ast.body.append(fv_force_use)
        return _def, _ast, fv_body

    def _replace_defaults(
        func_ast: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> None:
        """
        Replace default value expressions with None. Only the code object of
        the new function is transplanted onto the original function, so the
        recompiled defaults are discarded and the original ones remain in use.
        The expressions may not even evaluate at patch time, since they can
        refer to names that were only available when the function was
        originally defined, such as class attributes or enclosing function
        locals.
        """
        args = func_ast.args
        args.defaults = [
            ast.copy_location(ast.Constant(None), default) for default in args.defaults
        ]
        args.kw_defaults = [
            (
                None
                if default is None
                else ast.copy_location(ast.Constant(None), default)
            )
            for default in args.kw_defaults
        ]

    def _strip_annotations(
        func_ast: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> None:
        """
        Strip parameter and return annotations. Only the code object of the new
        function is transplanted onto the original function, so recompiled
        annotations are discarded and the original ones remain in use. On
        Python < 3.14 without ``from __future__ import annotations``, eager
        annotation expressions may refer to names unavailable at patch time,
        such as class attributes or enclosing function locals.
        """
        args = func_ast.args
        for arg in (
            *args.posonlyargs,
            *args.args,
            *args.kwonlyargs,
            args.vararg,
            args.kwarg,
        ):
            if arg is not None:
                arg.annotation = None
        func_ast.returns = None

    def _process_method(class_name: str) -> ast.Module:
        """
        Wrap the new method in a class to ensure the same mangling as would
        have been performed on the original method:

        def __patchy_freevars__():

            class SomeClass(object):
                def patched_func(self):
                    return some_globals(self.__some_mangled_prop)

            return SomeClass.patched_func
        """

        _def, _ast, fv_body = _process_freevars()
        _global = (
            ""
            if class_name in func.__code__.co_freevars
            else f"    global {class_name}\n"
        )
        class_src = f"{_global}    class {class_name}(object):\n        pass"
        attr_name = _mangle_name(class_name, func.__name__)
        ret = f"    return {class_name}.{attr_name}"
        to_parse = "\n".join([_def] + fv_body + [class_src, ret])
        new_source = _parse(to_parse)
        new_source.body[0].body[-2].body[0] = _ast  # type: ignore [attr-defined]
        return new_source

    def _process_function() -> ast.Module:
        _def, _ast, fv_body = _process_freevars()
        name = func.__name__
        ret = f"    return {name}"
        _global = [] if name in func.__code__.co_freevars else [f"    global {name}"]
        to_parse = "\n".join([_def] + _global + fv_body + ["    pass", ret])
        new_source = _parse(to_parse)
        new_source.body[0].body[-2] = _ast  # type: ignore [attr-defined]
        return new_source

    if class_name:
        new_source = _process_method(class_name)
    else:
        new_source = _process_function()

    # Compile and retrieve the new Code object
    localz: dict[str, Any] = {}
    new_code = cast(CodeType, _compile(new_source))

    exec(
        new_code,
        dict(func.__globals__),
        localz,
    )
    new_func = localz["__patchy_freevars__"]()

    # Put the new Code object in place
    func.__code__ = new_func.__code__
    # Store the modified source. This used to be attached to the function but
    # that is a bit naughty
    _source_map[func] = func_source
    _filename_map[filename] = func
    # Store the modified source in linecache, under the virtual filename, so
    # tools that read source through it, like tracebacks, pdb, and
    # inspect.getsource(), show it. Done the same way as doctest and timeit.
    # The None mtime means linecache.checkcache() never drops the entry.
    linecache.cache[filename] = (
        len(func_source),
        None,
        func_source.splitlines(keepends=True),
        filename,
    )


# Maps virtual filenames to the functions using them
_filename_map: WeakValueDictionary[str, Callable[..., Any]] = WeakValueDictionary()


def _get_filename(func: Callable[..., Any]) -> str:
    """
    Return the virtual filename for a function: the one it already has, if
    previously patched, or one not in use by any other live function. Different
    functions can share a qualified name, such as closures created by several
    calls to the same function, in which case a numeric suffix is added.
    """
    current = func.__code__.co_filename
    if _filename_map.get(current) is func:
        return current

    name = f"{func.__module__}.{func.__qualname__}"
    filename = f"<patchy: {name}>"
    number = 1
    while filename in _filename_map:
        number += 1
        filename = f"<patchy: {name} #{number}>"
    return filename


def _get_real_func(func: Callable[..., Any]) -> Callable[..., Any]:
    """
    Duplicates some of the logic implicit in inspect.getsource(). Basically
    some function-esque things, such as classmethods, aren't functions but we
    can peel back the layers to the underlying function very easily.

    Like inspect.getsource(), follow the __wrapped__ attributes set by
    functools.wraps(), so that the function changed is the one that the source
    came from, rather than a decorator's wrapper around it.
    """
    func = cast(Callable[..., Any], inspect.unwrap(func))
    if inspect.ismethod(func):
        return func.__func__
    else:
        return func


def _assert_ast_equal(func: Callable[..., Any], expected_source: str) -> None:
    current_source = _get_source(func)
    expected = ast.dump(ast.parse(expected_source))
    if ast.dump(ast.parse(current_source)) == expected:
        return

    # Also accept multi-line strings that are dedented along with the code, as
    # happens when the expected source is itself in an indented string.
    real_func = _get_real_func(func)
    if real_func not in _source_map:
        try:
            dedented = ast.parse(dedent(inspect.getsource(real_func)))
        except IndentationError:
            pass
        else:
            if ast.dump(dedented) == expected:
                return

    msg = (
        f"The code of '{func.__name__}' has changed from expected.\n"
        f"The current code is:\n{current_source}\n"
        f"The expected code is:\n{expected_source}"
    )
    raise ValueError(msg)
