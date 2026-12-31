"""The fast YAML reader must give exactly what PyYAML's own safe reader gives."""

from __future__ import annotations

import pytest
import yaml

from core.db import SEEDS_DIR
from core.yaml_reader import read_yaml


@pytest.mark.parametrize("path", sorted(SEEDS_DIR.glob("*.yaml")), ids=lambda path: path.name)
def test_every_data_file_reads_the_same_as_with_the_slow_reader(path) -> None:
    text = path.read_text("utf-8")
    assert repr(read_yaml(text)) == repr(yaml.safe_load(text))


def test_a_file_cannot_create_python_objects() -> None:
    with pytest.raises(yaml.YAMLError):
        read_yaml("!!python/object/apply:os.getcwd []")


def test_a_broken_file_is_still_a_yaml_error() -> None:
    with pytest.raises(yaml.YAMLError):
        read_yaml("rows: [1, 2")
