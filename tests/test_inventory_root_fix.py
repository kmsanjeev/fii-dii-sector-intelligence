from __future__ import annotations

from engines.education import m001_existing_education_logic_inventory as edu
from engines.marriage import m001_existing_marriage_logic_inventory as mar


def test_inventory_roots_point_to_repository_root(project_root):
    assert edu.ROOT.resolve() == project_root.resolve()
    assert mar.ROOT.resolve() == project_root.resolve()


def test_inventory_output_paths_are_inside_repository(project_root):
    edu_out = (edu.ROOT / "docs" / "current-state" / "p023" / "m001_inventory.json").resolve()
    assert edu_out.is_relative_to(project_root.resolve())
    assert mar.OUTPUT_PATH.resolve().is_relative_to(project_root.resolve())
