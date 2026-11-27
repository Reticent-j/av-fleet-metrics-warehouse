"""LookML can't be validated without a Looker instance, so check it against the schema.

Every ``${TABLE}.column`` must exist in the view's ``sql_table_name`` table, and every
``${view.field}`` reference must name a field the target view actually defines.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

LOOKML = Path(__file__).resolve().parents[1] / "lookml"


def parse_view(text: str) -> tuple[str, str, set[str], set[str]]:
    name = re.search(r"view:\s*(\w+)", text).group(1)
    table = re.search(r"sql_table_name:\s*([\w.]+)", text).group(1)
    fields = set(re.findall(r"(?:dimension|measure):\s*(\w+)", text))
    for block in re.finditer(r"dimension_group:\s*(\w+)\s*\{(.*?)\n  \}", text, re.S):
        timeframes = re.search(r"timeframes:\s*\[([^\]]*)\]", block.group(2)).group(1)
        for tf in (t.strip() for t in timeframes.split(",")):
            fields.add(f"{block.group(1)}_{tf}")
    columns = set(re.findall(r"\$\{TABLE\}\.(\w+)", text))
    return name, table, fields, columns


@pytest.fixture(scope="module")
def views() -> dict[str, tuple[str, set[str], set[str], str]]:
    out = {}
    for path in sorted((LOOKML / "views").glob("*.view.lkml")):
        text = path.read_text(encoding="utf-8")
        name, table, fields, columns = parse_view(text)
        out[name] = (table, fields, columns, text)
    return out


def test_views_reference_real_columns(con, views):
    for name, (table, _, columns, _) in views.items():
        schema, tbl = table.split(".")
        actual = set(
            con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = ? AND table_name = ?",
                [schema, tbl],
            ).df()["column_name"]
        )
        assert actual, f"{name}: table {table} does not exist"
        missing = columns - actual
        assert not missing, f"{name}: unknown columns {missing}"


def test_every_view_has_a_primary_key(views):
    for name, (_, _, _, text) in views.items():
        assert "primary_key: yes" in text, f"{name} has no primary key (fan-out risk)"


def test_field_references_resolve(views):
    texts = [t for (_, _, _, t) in views.values()]
    texts.append((LOOKML / "fleet.model.lkml").read_text(encoding="utf-8"))
    for text in texts:
        for view, field in re.findall(r"\$\{(\w+)\.(\w+)\}", text):
            if view == "TABLE":
                continue
            assert view in views, f"unknown view {view}"
            assert field in views[view][1], f"unknown field {view}.{field}"
    # drill_fields name fields of their own view
    for name, (_, fields, _, text) in views.items():
        for block in re.findall(r"drill_fields:\s*\[([^\]]*)\]", text):
            for field in (f.strip() for f in block.split(",")):
                assert field in fields, f"{name}: unknown drill field {field}"


def test_explore_joins_every_view(views):
    model = (LOOKML / "fleet.model.lkml").read_text(encoding="utf-8")
    joined = set(re.findall(r"join:\s*(\w+)", model)) | set(re.findall(r"explore:\s*(\w+)", model))
    assert set(views) <= joined
