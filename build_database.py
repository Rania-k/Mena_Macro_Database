"""
Project 1 - MENA Macro Database: automated pipeline from the IMF API to a validated database.

What it does (one command):
  1. EXTRACT  five World Economic Outlook (WEO) indicators for Algeria and five MENA peers
              from the IMF DataMapper API; raw replies are saved in data/raw/.
  2. LOAD     them into a SQLite database (output/mena_macro.db). Each run is stored as a new
              "vintage", so the database keeps history and revisions between WEO releases are visible.
  3. VALIDATE coverage, plausible ranges, duplicates and unusual jumps -> output/validation_report.md
  4. EXPORT   tidy CSVs for Tableau and an Excel workbook (built by make_excel.py).

Usage:
  python build_database.py            # download fresh data from the IMF
  python build_database.py --offline  # rebuild from the saved raw files
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from imf_api import fetch_datamapper, is_offline_flag, fetched_at  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
DB = OUT / "mena_macro.db"

COUNTRIES = {
    "DZA": "Algeria", "MAR": "Morocco", "TUN": "Tunisia",
    "EGY": "Egypt", "SAU": "Saudi Arabia", "ARE": "United Arab Emirates",
}
INDICATORS = {
    # code: (short name, unit, plausible min, plausible max)
    "NGDP_RPCH":   ("Real GDP growth", "% change", -30, 30),
    "PCPIPCH":     ("Inflation, average consumer prices", "% change", -10, 100),
    "BCA_NGDPD":   ("Current account balance", "% of GDP", -40, 40),
    "GGXCNL_NGDP": ("General government net lending/borrowing", "% of GDP", -40, 40),
    "GGXWDG_NGDP": ("General government gross debt", "% of GDP", 0, 250),
}
FIRST_YEAR = 2000
# WEO tables mix outturns and IMF staff projections. The October 2026 WEO treats 2026 onward
# as projections (for some countries 2025 is still an estimate); we flag them explicitly.
FIRST_PROJECTION_YEAR = 2026
JUMP_THRESHOLD_SD = 3.0  # flag year-on-year changes larger than 3 standard deviations


SCHEMA = """
CREATE TABLE IF NOT EXISTS countries (
    iso3 TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS indicators (
    code TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
    min_plausible REAL, max_plausible REAL, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS observations (
    iso3 TEXT NOT NULL REFERENCES countries(iso3),
    indicator TEXT NOT NULL REFERENCES indicators(code),
    year INTEGER NOT NULL,
    value REAL NOT NULL,
    is_projection INTEGER NOT NULL,
    vintage TEXT NOT NULL,
    PRIMARY KEY (iso3, indicator, year, vintage));
CREATE TABLE IF NOT EXISTS load_log (
    vintage TEXT PRIMARY KEY, loaded_at TEXT NOT NULL, rows_loaded INTEGER NOT NULL, mode TEXT NOT NULL);
-- latest vintage only: what dashboards and analysts should normally use
CREATE VIEW IF NOT EXISTS latest AS
    SELECT o.* FROM observations o
    WHERE o.vintage = (SELECT MAX(vintage) FROM observations);
"""


def extract(offline: bool) -> tuple[pd.DataFrame, str]:
    frames = []
    for code in INDICATORS:
        df = fetch_datamapper(code, offline=offline)
        df = df[df["country"].isin(COUNTRIES) & (df["year"] >= FIRST_YEAR)].copy()
        df["indicator"] = code
        frames.append(df)
    data = pd.concat(frames, ignore_index=True).rename(columns={"country": "iso3"})
    data["is_projection"] = (data["year"] >= FIRST_PROJECTION_YEAR).astype(int)
    vintage = fetched_at(f"datamapper_{next(iter(INDICATORS))}.json")
    return data, vintage


def load(data: pd.DataFrame, vintage: str, mode: str) -> int:
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    con.executemany("INSERT OR REPLACE INTO countries VALUES (?, ?)", COUNTRIES.items())
    con.executemany(
        "INSERT OR REPLACE INTO indicators VALUES (?, ?, ?, ?, ?, ?)",
        [(c, n, u, lo, hi, "IMF World Economic Outlook via DataMapper API")
         for c, (n, u, lo, hi) in INDICATORS.items()],
    )
    rows = data.assign(vintage=vintage)[["iso3", "indicator", "year", "value", "is_projection", "vintage"]]
    con.executemany("INSERT OR REPLACE INTO observations VALUES (?, ?, ?, ?, ?, ?)",
                    rows.itertuples(index=False, name=None))
    con.execute("INSERT OR REPLACE INTO load_log VALUES (?, ?, ?, ?)",
                (vintage, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), len(rows), mode))
    con.commit()
    con.close()
    return len(rows)


def validate(data: pd.DataFrame) -> list[str]:
    """Data-quality checks. Returns markdown lines for the report."""
    lines = ["# Validation report", "",
             f"Rows checked: {len(data)} | Countries: {data['iso3'].nunique()} | "
             f"Indicators: {data['indicator'].nunique()} | Years: {data['year'].min()}-{data['year'].max()}", ""]
    issues = 0

    # 1. Duplicates
    dups = data.duplicated(["iso3", "indicator", "year"]).sum()
    lines += [f"## 1. Duplicate keys: {dups}", ""]
    issues += int(dups > 0)

    # 2. Coverage: missing years in each country x indicator
    lines += ["## 2. Coverage (missing years, outturns only)", "",
              "| Country | Indicator | Missing years |", "|---|---|---|"]
    expected = set(range(FIRST_YEAR, FIRST_PROJECTION_YEAR))
    missing_any = False
    for iso in COUNTRIES:
        for code in INDICATORS:
            have = set(data.query("iso3 == @iso and indicator == @code")["year"])
            gap = sorted(expected - have)
            if gap:
                missing_any = True
                span = f"{gap[0]}-{gap[-1]} ({len(gap)} yrs)" if len(gap) > 3 else ", ".join(map(str, gap))
                lines.append(f"| {COUNTRIES[iso]} | {code} | {span} |")
    if not missing_any:
        lines.append("| all | all | none |")
    issues += int(missing_any)
    lines.append("")

    # 3. Plausible ranges
    lines += ["## 3. Values outside plausible range", ""]
    out_rows = []
    for code, (_, _, lo, hi) in INDICATORS.items():
        bad = data[(data["indicator"] == code) & ((data["value"] < lo) | (data["value"] > hi))]
        out_rows += [f"- {COUNTRIES[r.iso3]} {code} {r.year}: {r.value:.1f} (range {lo} to {hi})"
                     for r in bad.itertuples()]
    lines += out_rows or ["- none"]
    issues += int(bool(out_rows))
    lines.append("")

    # 4. Unusual jumps (year-on-year change > k standard deviations of that series' changes)
    lines += [f"## 4. Unusual year-on-year jumps (> {JUMP_THRESHOLD_SD:.0f} s.d.) - review, not errors", ""]
    jumps = []
    for (iso, code), g in data.sort_values("year").groupby(["iso3", "indicator"]):
        d = g.set_index("year")["value"].diff().dropna()
        if len(d) < 5 or d.std() == 0:
            continue
        z = (d - d.mean()) / d.std()
        for yr, zz in z[z.abs() > JUMP_THRESHOLD_SD].items():
            jumps.append(f"- {COUNTRIES[iso]} {code} {yr}: change {d[yr]:+.1f} (z = {zz:+.1f})")
    lines += jumps or ["- none"]
    lines += ["", f"**Summary:** {issues} check(s) with findings; {len(jumps)} jump(s) flagged for review.",
              "Large jumps usually reflect real shocks (e.g. the 2009 oil-price collapse, the 2020 COVID-19 shock and the 2021 rebound) "
              "and are kept; they are flagged so an analyst confirms them before use."]
    return lines


def revisions_since_previous_vintage() -> list[str]:
    con = sqlite3.connect(DB)
    vintages = [v for (v,) in con.execute("SELECT DISTINCT vintage FROM observations ORDER BY vintage")]
    if len(vintages) < 2:
        con.close()
        return ["", "## 5. Revisions vs previous vintage", "",
                "- Only one vintage loaded so far. Re-run after the next WEO release to see revisions."]
    prev, cur = vintages[-2], vintages[-1]
    q = """SELECT c.iso3, c.indicator, c.year, p.value AS old, c.value AS new
           FROM observations c JOIN observations p
             ON c.iso3=p.iso3 AND c.indicator=p.indicator AND c.year=p.year
           WHERE c.vintage=? AND p.vintage=? AND ABS(c.value-p.value) > 0.05"""
    rev = pd.read_sql(q, con, params=(cur, prev))
    con.close()
    lines = ["", f"## 5. Revisions: {prev} -> {cur}", "", f"- {len(rev)} values revised by more than 0.05"]
    lines += [f"- {COUNTRIES[r.iso3]} {r.indicator} {r.year}: {r.old:.1f} -> {r.new:.1f}"
              for r in rev.head(40).itertuples()]
    return lines


def export(data: pd.DataFrame) -> None:
    d = data.copy()
    d["country"] = d["iso3"].map(COUNTRIES)
    d["indicator_name"] = d["indicator"].map(lambda c: INDICATORS[c][0])
    d["unit"] = d["indicator"].map(lambda c: INDICATORS[c][1])
    d["status"] = d["is_projection"].map({0: "Actual/estimate", 1: "IMF projection"})
    long_cols = ["country", "iso3", "indicator", "indicator_name", "unit", "year", "value", "status"]
    d.sort_values(["iso3", "indicator", "year"])[long_cols].to_csv(OUT / "mena_macro_long.csv", index=False)
    wide = d.pivot_table(index=["country", "iso3", "year"], columns="indicator", values="value").reset_index()
    wide.to_csv(OUT / "mena_macro_wide.csv", index=False)


def main() -> None:
    offline = is_offline_flag()
    data, vintage = extract(offline)
    n = load(data, vintage, "offline" if offline else "online")
    report = validate(data) + revisions_since_previous_vintage()
    (OUT / "validation_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    export(data)
    print(f"Loaded {n} rows (vintage {vintage}) into {DB.name}; "
          f"report -> output/validation_report.md; CSVs -> output/")


if __name__ == "__main__":
    main()
