import pytest

from schemamap.core.inventory import (
    ForeignKey,
    SchemaInventory,
    TableInventory,
    compare_schema,
)

FK = ForeignKey(columns=("district_id",), ref_table="district", ref_columns=("district_id",))


def schema(*tables: TableInventory, name: str = "shop") -> SchemaInventory:
    return SchemaInventory(name=name, tables=tables)


def table(name: str, rows: int, fks: tuple[ForeignKey, ...] = (), **kw) -> TableInventory:
    return TableInventory(name=name, columns=("id",), row_count=rows, foreign_keys=fks, **kw)


def test_identical_copies_match():
    copy = schema(table("district", 2), table("account", 3, (FK,)))
    result = compare_schema("shop", {"ref": copy, "pg": copy})
    assert all(row.rows_match for row in result.tables)
    assert [fk.everywhere for fk in result.foreign_keys] == [True]


def test_names_match_case_insensitively():
    result = compare_schema(
        "shop", {"ref": schema(table("Account", 3)), "my": schema(table("account", 3))}
    )
    assert len(result.tables) == 1
    assert result.tables[0].rows_match


def test_missing_table_and_row_difference_are_visible():
    ref = schema(table("district", 2), table("account", 3))
    copy = schema(table("district", 1))
    rows = {r.table: r for r in compare_schema("shop", {"ref": ref, "my": copy}).tables}
    assert rows["district"].row_counts == {"ref": 2, "my": 1}
    assert rows["account"].row_counts == {"ref": 3, "my": None}
    assert not rows["district"].rows_match and not rows["account"].rows_match


def test_missing_schema_counts_as_missing_everything():
    result = compare_schema("shop", {"ref": schema(table("district", 2)), "my": None})
    assert result.tables[0].row_counts == {"ref": 2, "my": None}


def test_missing_foreign_keys_are_listed_per_direction():
    ref = schema(table("district", 2), table("account", 3, (FK,)))
    copy = schema(table("district", 2), table("account", 3))
    result = compare_schema("shop", {"ref": ref, "pg": copy})
    assert [fk.table for fk in result.missing_foreign_keys("ref", "pg")] == ["account"]
    assert result.missing_foreign_keys("pg", "ref") == []


def test_key_into_another_schema_is_not_the_same_key():
    elsewhere = FK.model_copy(update={"ref_schema": "BIRD"})
    ref = schema(table("account", 3, (FK,)))
    copy = schema(table("account", 3, (elsewhere,)))
    result = compare_schema("shop", {"ref": ref, "my": copy})
    assert len(result.foreign_keys) == 2
    assert {fk.ref_schema for fk in result.missing_foreign_keys("ref", "my")} == {None}


def test_tables_differing_only_in_case_are_an_error():
    with pytest.raises(ValueError, match="differ only in case"):
        compare_schema("shop", {"my": schema(table("Team", 1), table("team", 1))})


def test_unique_key_detection():
    t = table("line", 2, primary_key=("order_id", "line_no"), unique_keys=(("Code",),))
    assert t.has_unique_key(["LINE_NO", "order_id"])
    assert t.has_unique_key(["code"])
    assert not t.has_unique_key(["order_id"])
