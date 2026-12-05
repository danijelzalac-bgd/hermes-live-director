"""Root plugin entry point for Hermes Live Director.

The Hermes host loads this module and calls :func:`register(ctx)`.
Everything else lives in the ``hermes_live_director`` sub-package, which
keeps the Python side pip-installable (``pyproject.toml`` lists
``packages = ["hermes_live_director"]``) and still presents a single
top-level ``register`` to Hermes.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from hermes_live_director import register  # noqa: E402

__all__ = ["register"]
