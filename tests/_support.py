"""Shared helpers for the subprocess-driven end-to-end tests.

These tests run child ``pytest`` processes to exercise the plugin for real. How
the plugin gets into those children depends on how flakedoctor is available:

* **Installed** (CI, and every real user): pytest auto-loads it via the
  ``pytest11`` entry point. Passing ``-p flakedoctor._plugin`` *on top of that*
  registers the same module under a second name, and pytest aborts with
  "Plugin already registered under a different name". So we must NOT force it.
* **Bare source tree** (local ``PYTHONPATH=src``, not installed): there is no
  entry point, so the child must be told to load the plugin with ``-p``.

``plugin_load_args()`` returns whichever is correct for the current environment,
so the suite passes both when installed and when run straight from ``src``.
"""

from __future__ import annotations

import sys
from importlib.metadata import entry_points
from pathlib import Path


def _plugin_autoloads() -> bool:
    """True when an installed flakedoctor will auto-load its plugin via the
    ``pytest11`` entry point (so forcing it with ``-p`` would double-register)."""
    return any(ep.name == "flakedoctor" for ep in entry_points(group="pytest11"))


def plugin_load_args() -> list[str]:
    """``["-p", "flakedoctor._plugin"]`` only when the entry point won't."""
    return [] if _plugin_autoloads() else ["-p", "flakedoctor._plugin"]


def pytest_argv(*args: str) -> list[str]:
    """A ``python -m pytest ...`` argv that loads the plugin exactly once."""
    return [sys.executable, "-m", "pytest", *plugin_load_args(), *args]


HASHSEED_FLAKY = '''\
def test_first_fruit():
    fruits = {"apple", "banana", "cherry", "date", "elderberry", "fig"}
    assert next(iter(fruits)) not in {"apple", "banana", "elderberry"}
'''


def pin_hashseed_samples(directory: Path) -> None:
    """Make unseeded E2E probes sample both real outcomes, without faking results.

    On supported CPython versions seed 0 fails this corpus and seed 2 passes
    it. The test parent replaces only explicitly unset child seeds, cycling
    within each phase. The actual subprocess runner, explicit sweep seeds,
    confirmation, counterfactuals, and printed reproduction command are unchanged.
    """
    (directory / "conftest.py").write_text(
        """\
from collections import defaultdict
from dataclasses import replace
from itertools import cycle
from unittest.mock import patch

import pytest
from flakedoctor._runner import SubprocessRunner


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    samples = defaultdict(lambda: cycle(("0", "2")))
    run = SubprocessRunner.run

    def with_sample(runner, probe, timeout):
        if "PYTHONHASHSEED" in probe.env and probe.env["PYTHONHASHSEED"] is None:
            probe = replace(probe, env={
                **probe.env, "PYTHONHASHSEED": next(samples[probe.label])
            })
        return run(runner, probe, timeout)

    with patch.object(SubprocessRunner, "run", with_sample):
        return (yield)
""",
        encoding="utf-8",
    )
