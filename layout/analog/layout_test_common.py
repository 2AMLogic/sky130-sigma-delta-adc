"""Shared loader and subprocess recorders for the `layout/analog` test
modules (issue #355, #400, #575).

Imported by the per-generator test modules (`test_drc_guard.py`,
`test_gen_blocks.py`, `test_integrator_summing_pair.py`,
`test_anchor_collection.py`, `test_net_finishing.py`,
`test_router_shared.py`), which discover places beside it on `sys.path`
exactly as they do for `layout_common`; `layout/test_top_lvs.py` puts this
directory on `sys.path` for `Klt` the way `layout/test_gen_adc_top.py` does
for `load_generator`. The module name is deliberately NOT
`test_`-prefixed, so neither `python3 -I -m unittest discover -s layout/analog
-p 'test_*.py'` nor any wider discovery may collect it: there is nothing to
test here.

`layout/analog/` is a directory name, not an importable package path under
`python3 -I` (isolated mode drops CWD and PYTHONPATH), and the generators
import their siblings (`layout_common`) as top-level modules -- loading them
under a package-relative name would double-import those siblings. So each
generator is executed from its path under a synthetic module name instead,
the `sim/` benches' `runner_test_common.load_runner` pattern.

Before #355 each test module pasted its own copy of this helper; the copies
were byte-identical, so a fix to one (a leak, a naming collision) never
reached the other three. One definition each, in one place, same behaviour:
the synthetic module name is unchanged, so anything naming it -- a
`mock.patch` target, an error message -- sees what it saw before.
"""
import importlib.util
import pathlib
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent


class Recorder:
    """A `layout_common.run` stand-in that records each (argv, cwd) and
    replies in order.

    `replies` holds one ``(stdout, stderr)`` pair per expected call, in call
    order; `calls` comes back as ``([argv...], cwd)`` in the order the flow
    made them, so a test pins the command lines, their working directory and
    the call order without a toolchain.  Before #400 `test_gen_blocks.py`
    and `test_net_finishing.py` each carried a copy, differing only in
    whether a reply was a bare stdout or the pair.
    """

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[tuple[list[str], pathlib.Path | None]] = []

    def __call__(self, cmd, cwd=None, check=True):
        self.calls.append((list(cmd), cwd))
        reply = mock.Mock()
        reply.stdout, reply.stderr = self.replies.pop(0)
        return reply


class Klt:
    """A `subprocess.run` stand-in for the LVS drivers' compare and check
    (issue #575): records each call and replies in order.

    `replies` holds one ``(stdout, stderr, returncode)`` triple per expected
    call, in call order; `calls` comes back as ``(argv, cwd, staged)``, where
    `staged` is the text of the ``req.json`` and ``ref.spice`` the driver had
    written into `cwd` when it made the call -- the scratch directory is gone
    by the time the driver returns, so it is read here or not at all, and it
    is empty where the driver stages nothing.  A call with no reply left
    raises `IndexError`: a driver that runs klt once more than a test staged
    fails there rather than passing on a default.
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[tuple[list[str], pathlib.Path | None, dict[str, str]]] = []

    def __call__(self, cmd, cwd=None, **kwargs):
        here = pathlib.Path(cwd) if cwd is not None else pathlib.Path.cwd()
        staged = {name: (here / name).read_text()
                  for name in ("req.json", "ref.spice") if (here / name).exists()}
        self.calls.append((list(cmd), cwd, staged))
        stdout, stderr, returncode = self.replies.pop(0)
        return mock.Mock(stdout=stdout, stderr=stderr, returncode=returncode)


def load_generator(rel: str):
    """Load a generator module by path: 'layout/analog/...' is not importable."""
    spec = importlib.util.spec_from_file_location(
        rel.replace("/", "_") + "_under_test", HERE / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
