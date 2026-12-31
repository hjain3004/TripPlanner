"""Reads YAML with PyYAML's compiled safe loader: the same rows, about nine times faster.

The card files are large, and the app, the review tools and most tests read them again and again.
"""

from __future__ import annotations

from typing import Any

import yaml

# Some installs of PyYAML come without the compiled loader; the plain one gives the same rows.
_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def read_yaml(source: str | bytes) -> Any:
    """What ``yaml.safe_load`` returns. Like it, this never creates Python objects."""
    return yaml.load(source, Loader=_LOADER)  # noqa: S506 - both loaders are the safe ones
