#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Where the repository is, and a refusal when the answer is not the repository.

    import repo
    ROOT = repo.root(__file__)

The root is derived from the calling tool's own path (the parent of `tools/`) and then VERIFIED.

The lesson that made this a helper: a tool that trusts the path it derives works on the machine
it was written on and lies everywhere else. Copied into a sandbox at `/tools`, a hygiene check
derived `/` as the repository root and walked the whole filesystem. It did not fail. It printed
thousands of files and thousands of "duplicates", every one a system binary against another, a
long and confident report that was entirely fiction. Two sibling checks in the same place printed
"nothing found" from a directory that held nothing, which reads exactly like a clean run.

An empty tree and a clean tree are different facts. So the root is accepted only when the
markers below exist there, which is a fact per marker with no judgement in it. When they do not,
the tool stops with exit code 2, NOT ESTABLISHED: neither a pass (0) nor a finding (1), because
nothing is known.

One helper, imported by every tool, because the charter's rule on duplicates covers code too.
"""

import os
import sys

# Three markers, not one: a single AGENTS.md exists in plenty of trees.
MARKERS = ('AGENTS.md', 'personas', 'workspaces')


def root(here):
    """The repository root for the tool whose `__file__` is `here`, or exit 2."""
    path = os.path.dirname(os.path.dirname(os.path.abspath(here)))
    missing = [m for m in MARKERS if not os.path.exists(os.path.join(path, m))]
    if missing:
        sys.stderr.write('NOT ESTABLISHED: %s is not the repository (missing %s), so there is '
                         'nothing to measure. An empty walk is not a clean one.\n'
                         % (path, ', '.join(missing)))
        raise SystemExit(2)
    return path


def console():
    """Never let a console's code page kill a report.

    A report quotes file content, and a Windows console on a legacy code page raises
    UnicodeEncodeError on the first character it cannot show. A check that dies halfway prints
    half a report, and half a report reads like a short clean one. Unshowable characters become
    `?` instead.
    """
    try:
        sys.stdout.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass
