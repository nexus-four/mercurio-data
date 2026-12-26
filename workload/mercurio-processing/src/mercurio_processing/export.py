"""Export the cleaned Parquet tables to CSV, ready to upload to Google Drive as Google Sheets.

    uv run mercurio-export --processed ..\\..\\..\\processed --out ..\\..\\..\\export_csv
"""

import argparse
from pathlib import Path

import pandas as pd

SHEETS_CELL_LIMIT = 10_000_000  # Google Sheets: max cells per spreadsheet


def export_csv(processed: Path, out: Path) -> dict[str, tuple[int, int]]:
    """Write one CSV per Parquet file. Returns {table: (rows, columns)}."""
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, tuple[int, int]] = {}
    files = sorted(processed.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no .parquet files in {processed}")
    for f in files:
        df = pd.read_parquet(f)
        for c in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[c]):
                df[c] = df[c].dt.strftime("%Y-%m-%d %H:%M:%S")  # blank when missing
        df.to_csv(out / f"{f.stem}.csv", index=False, encoding="utf-8")
        result[f.stem] = df.shape
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Export cleaned tables to CSV for Google Sheets")
    ap.add_argument("--processed", type=Path, default=Path("data/processed"))
    ap.add_argument("--out", type=Path, default=Path("data/export_csv"))
    a = ap.parse_args()
    for name, (rows, cols) in export_csv(a.processed, a.out).items():
        cells = rows * cols
        note = "  <-- over the Google Sheets limit!" if cells > SHEETS_CELL_LIMIT else ""
        print(f"{name:32s} {rows:>8,} rows x {cols:>2} cols = {cells:>9,} cells{note}")
    print(f"\nCSV files written to: {a.out.resolve()}")
