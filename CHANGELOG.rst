=========
Changelog
=========

4.0.0 (2026-12-31)
------------------

* Preserve the contents of multi-line strings when patching nested functions and methods.
  Previously, the indentation removed from the function was also removed from its strings, and strings with less indented contents caused an ``IndentationError``.

  This change is backwards incompatible for patches that include lines from inside such strings, other than docstrings.
  Those lines now need to use their original indentation, otherwise the patch will fail to apply with a ``ValueError``.
  For example, take this method:

  .. code-block:: python

      class Artist:
          def get_names(self):
              return self.query("""
                  SELECT name
                  FROM artists
              """)

  A patch that previously looked like this:

  .. code-block:: diff

      @@ -2,3 +2,3 @@
           return self.query("""
      -        SELECT name
      +        SELECT DISTINCT name
               FROM artists

  …now needs to indent the lines inside the string by four more spaces, matching the original source:

  .. code-block:: diff

      @@ -2,3 +2,3 @@
           return self.query("""
      -            SELECT name
      +            SELECT DISTINCT name
                   FROM artists

  `PR #650 <https://github.com/adamchainz/patchy/pull/650>`__.

* Drop Python 3.10 support.

  `PR #625 <https://github.com/adamchainz/patchy/pull/625>`__.

* Support passing a dotted path string as ``func`` to ``replace()``, matching the documentation and ``patch()`` / ``unpatch()`` / ``temp_patch()``.

  `PR #639 <https://github.com/adamchainz/patchy/pull/639>`__.

* Avoid evaluating preserved free variables at runtime when a patched function falls off the end of its body.
  This change fixes ``NameError`` for unbound closure variables and backwards line-number jumps in tracebacks and debuggers.

  `PR #640 <https://github.com/adamchainz/patchy/pull/640>`__.

* Strip decorators before recompiling patched functions so decorators are not re-executed at patch time, fixing patching of ``@property`` getters, wrapped functions, and functions with side-effecting or locally-scoped decorators.

  `PR #641 <https://github.com/adamchainz/patchy/pull/641>`__.

* Strip parameter and return type annotations before recompiling patched functions, fixing ``NameError`` on Python < 3.14 without ``from __future__ import annotations`` when annotations reference class attributes or enclosing function locals.

  `PR #642 <https://github.com/adamchainz/patchy/pull/642>`__.

* Fix patching private (double-underscore mangled) methods on classes.

  `PR #643 <https://github.com/adamchainz/patchy/pull/643>`__.

* Preserve enclosing class name mangling when patching nested functions defined inside class methods.

  `PR #644 <https://github.com/adamchainz/patchy/pull/644>`__.

* Support decorating ``async def`` functions with ``temp_patch()``.

  `PR #645 <https://github.com/adamchainz/patchy/pull/645>`__.

* Fix patching functions wrapped by decorators that use ``functools.wraps()``.
  The original function is now patched, rather than the decorator’s wrapper having its code replaced, which dropped the decorator’s behaviour.

  `PR #646 <https://github.com/adamchainz/patchy/pull/646>`__.

* Support overlapping uses of the same ``temp_patch()`` object, such as concurrent or recursive calls of a decorated function.
  The patch is now applied when the first use starts and unapplied when the last one ends, where previously the second use raised ``ValueError``.

  `PR #647 <https://github.com/adamchainz/patchy/pull/647>`__.

* Use distinct virtual filenames for patched functions that share a qualified name, such as closures created by several calls to the same function.
  This change fixes tracebacks, ``inspect.getsource()``, and other tools showing the source of the most recently patched one for all of them.

  `PR #648 <https://github.com/adamchainz/patchy/pull/648>`__.

* Support decorating generator and async generator functions with ``temp_patch()``.
  Previously, the patch was unapplied before the generator’s body ran.

  `PR #649 <https://github.com/adamchainz/patchy/pull/649>`__.

3.1.0 (2026-08-22)
------------------

* Fix the ``temp_patch`` decorator form to return the decorated function’s return value.

  `PR #619 <https://github.com/adamchainz/patchy/pull/619>`__.

* Fix patching functions whose argument default values refer to names that are unavailable at patch time, such as class attributes or enclosing function locals.
  Such default value expressions previously raised ``NameError`` when re-evaluated during patching.
  They are now replaced with ``None`` before recompilation, since patchy discards their values anyway, keeping the original function’s default values.

  `PR #620 <https://github.com/adamchainz/patchy/pull/620>`__.
  Thanks to Anton Kovalevich for the initial work in `PR #431 <https://github.com/adamchainz/patchy/pull/431>`__.

* Store patched source with Python’s `linecache module <https://docs.python.org/3/library/linecache.html>`__, under a per-function virtual filename like ``<patchy: example.some_func>``.
  This makes tracebacks, ``pdb``, ``inspect.getsource()``, and other tools show the patched source code.

  `PR #621 <https://github.com/adamchainz/patchy/pull/621>`__.
  Thanks to Michael Bianco for the initial work in `PR #542 <https://github.com/adamchainz/patchy/pull/542>`__.

3.0.0 (2026-08-19)
------------------

* Apply patches in-memory with `unipatch <https://pypi.org/project/unipatch/>`__, a pure-Python implementation of unified diff built especially for patchy.

  unipatch supersedes using the GNU ``patch`` commandline utility, speeding up patching significantly (milliseconds down to microseconds) and extending support to Windows.
  unipatch tries to follow the implementation of ``patch`` as closely as possible, so patches should continue to work.

  `PR #618 <https://github.com/adamchainz/patchy/pull/618>`__.

* Support Python 3.15.

* Switch package build backend from setuptools to `uv_build <https://docs.astral.sh/uv/concepts/build-backend/>`__.
  This makes builds with uv about nine times faster, since uv runs the backend natively, without creating a build environment or spawning a Python process.
  Additionally, source distributions no longer include test files, which setuptools previously included incompletely, missing the files needed to actually run them.

* Drop Python 3.9 support.

2.10.0 (2025-09-09)
-------------------

* Support Python 3.14.

2.9.0 (2024-10-25)
------------------

* Drop Python 3.8 support.

* Support Python 3.13.

2.8.0 (2023-07-10)
------------------

* Drop Python 3.7 support.

2.7.0 (2023-06-16)
------------------

* Support Python 3.12.

2.6.1 (2023-01-16)
------------------

* Use the ``--force`` flag to ``patch``, so it doesn’t hang waiting input for invalid reverse patches.
  This seems to happen with the new version on macOS.

2.6.0 (2022-05-11)
------------------

* Support Python 3.11.

2.5.0 (2022-01-10)
------------------

* Drop Python 3.6 support.

2.4.0 (2021-08-11)
------------------

* Add type hints.

2.3.0 (2021-05-10)
------------------

* Support Python 3.10.

* Stop distributing tests to reduce package size. Tests are not intended to be
  run outside of the tox setup in the repository. Repackagers can use GitHub's
  tarballs per tag.

2.2.0 (2020-12-13)
------------------

* Drop Python 3.5 support.
* Move license from BSD to MIT License.

2.1.0 (2020-02-20)
------------------

* Support Python 3.9.
* Use Python 3.9's ``pkgutil.resolve_name()``
  (`docs <https://docs.python.org/3.9/library/pkgutil.html#pkgutil.resolve_name>`__)
  to import names by strings, and depend on the
  `backport package <https://pypi.org/project/pkgutil_resolve_name/>`__ on
  older Python versions.

2.0.0 (2019-11-15)
------------------

* Drop Python 2 support, only Python 3.5-3.8 is supported now. Python 3.4 was
  dropped as it has reached its end of life.
* Converted setuptools metadata to configuration file. This meant removing the
  ``__version__`` attribute from the package. If you want to inspect the
  installed version, use
  ``importlib.metadata.version("patchy")``
  (`docs <https://docs.python.org/3.8/library/importlib.metadata.html#distribution-versions>`__ /
  `backport <https://pypi.org/project/importlib-metadata/>`__).

1.5.0 (2019-02-15)
------------------

* Support cases where the function or class name is not in the freevars. This
  allows patching ``__init__`` of a class, or patching a recursive module-level
  function.
* Support patching objects provided by dotted path string.

1.4.0 (2017-05-13)
------------------

* Added new function ``patchy.replace()``, that can be used to directly assign
  new source code to a function, without having to make a patch.

1.3.2 (2017-03-13)
------------------

* Support freevars and methods that call mangled methods.

1.3.1 (2016-05-24)
------------------

* Fixed ``setup.py`` to not fix the version of ``six`` required.
* Fixed install instruction in README.
* Added ``patchy.mc_patchface()`` as an alias for ``patchy.patch()`` because
  memes.

1.3.0 (2015-12-09)
------------------

* Remove dependency on ``pylru`` by using a simpler caching strategy

1.2.0 (2015-07-23)
------------------

* Pirate mascot!
* Patching caches the patched and unpatched versions, so unpatching and repeat
  patching/unpatching are both faster
* Patching doesn't attach an attribute to the function object any more

1.1.0 (2015-06-16)
------------------

* Fixed code compilation to use the ``__future__`` flags from the function that
  is being patched
* Added ``unpatch`` method
* Added ``temp_patch`` context manager/decorator

1.0.0 (2015-06-09)
---------------------

* First release on PyPI, featuring ``patch`` function.
