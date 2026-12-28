"""ID remapping between two annotation tables."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from flywire_agent.cli.app import app
from flywire_agent.resolution.remap import build_id_map, remap_ids

# 18-digit IDs one apart: float64 cannot tell these from each other.
A, B, C, D, E, F = (720575940600000001 + i for i in range(6))
A2, B2 = 720575940700000001, 720575940700000003


def _table(path: Path, rows: list[tuple[int, int]]) -> Path:
    path.write_text("root_id\tsupervoxel_id\n" + "".join(f"{r}\t{s}\n" for r, s in rows))
    return path


@pytest.fixture
def tables(tmp_path: Path) -> tuple[Path, Path]:
    old = _table(tmp_path / "old.tsv", [(A, 11), (B, 12), (C, 13), (D, 14), (E, 15), (F, 15)])
    # A and B moved, C unchanged, D gone, E and F share a supervoxel in the old table.
    new = _table(tmp_path / "new.tsv", [(A2, 11), (B2, 12), (C, 13), (E, 15)])
    return old, new


def test_every_status_and_exact_64_bit_ids(tables: tuple[Path, Path]) -> None:
    got = {int(o): (n, s) for o, n, s in build_id_map(*tables).itertuples(index=False)}
    assert (int(got[A][0]), got[A][1]) == (A2, "moved")
    assert (int(got[B][0]), got[B][1]) == (B2, "moved")
    assert (int(got[C][0]), got[C][1]) == (C, "unchanged")
    assert got[D][1] == "not_found"
    assert got[E][1] == got[F][1] == "ambiguous"


def test_valid_id_survives_a_changed_anchor(tmp_path: Path) -> None:
    old = _table(tmp_path / "old.tsv", [(A, 11)])
    new = _table(tmp_path / "new.tsv", [(A, 99)])
    row = build_id_map(old, new).iloc[0]
    assert (int(row["new_id"]), row["status"]) == (A, "unchanged")


def test_lookup_keeps_order_and_flags_unknown_ids(tables: tuple[Path, Path]) -> None:
    out = remap_ids([C, 123, A], build_id_map(*tables))
    assert out["old_id"].tolist() == [C, 123, A]
    assert out["status"].tolist() == ["unchanged", "unknown_id", "moved"]


def test_wrong_file_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.tsv"
    bad.write_text("a\tb\n1\t2\n")
    with pytest.raises(ValueError, match="not a FlyWire annotation table"):
        build_id_map(bad, bad)


def test_cli_writes_csv_and_exit_code_reports_gaps(tables: tuple[Path, Path], tmp_path: Path) -> None:
    ids = tmp_path / "ids.txt"
    ids.write_text(f"{A}\n{C}\n")
    out = tmp_path / "out.csv"
    args = ["remap", str(tables[0]), str(tables[1]), "--ids", str(ids), "-o", str(out)]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert out.read_text().splitlines()[1] == f"{A},{A2},moved"
    ids.write_text(f"{D}\n")
    assert CliRunner().invoke(app, args).exit_code == 4
