"""
Builds output/MENA_Macro_Workbook.xlsx from the database exports.

Sheets
  README          what is in the workbook, source and vintage
  Data            every observation as an Excel Table (ready for a PivotTable)
  Peer_Comparison period averages computed with live AVERAGEIFS formulas
  Algeria_Profile Algeria's indicators by year + line chart (actuals vs projections marked)
  Validation      the data-quality checks from build_database.py

Run after build_database.py:  python make_excel.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
NAVY = "1F3A5F"
HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor=NAVY)
PROJ_FILL = PatternFill("solid", fgColor="EEF2F7")

PERIODS = [("2010-2014", 2010, 2014), ("2015-2019", 2015, 2019), ("2020-2025", 2020, 2025),
           ("2026-2031 (proj.)", 2026, 2031)]


def header(ws, row, values):
    for j, v in enumerate(values, 1):
        c = ws.cell(row=row, column=j, value=v)
        c.font, c.fill = HEAD, FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def autosize(ws, widths=None):
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        longest = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[letter].width = (widths or {}).get(letter, min(max(10, longest + 2), 45))


def main() -> None:
    long = pd.read_csv(OUT / "mena_macro_long.csv")
    wb = Workbook()

    # README -----------------------------------------------------------------------------
    ws = wb.active
    ws.title = "README"
    notes = [
        ("MENA Macro Workbook", True),
        ("Source: IMF World Economic Outlook (WEO), downloaded with the IMF DataMapper API by build_database.py.", False),
        ("Countries: Algeria, Morocco, Tunisia, Egypt, Saudi Arabia, United Arab Emirates. Years 2000-2031.", False),
        ("Values from 2026 onward are IMF staff projections (shaded in Algeria_Profile).", False),
        ("Data: one row per country x indicator x year, stored as an Excel Table for PivotTables.", False),
        ("Peer_Comparison: period averages calculated live with AVERAGEIFS formulas on the Data table.", False),
        ("Validation: automated data-quality checks (coverage, ranges, duplicates, unusual jumps).", False),
    ]
    for i, (t, bold) in enumerate(notes, 1):
        ws.cell(row=i, column=1, value=t).font = Font(bold=bold, size=14 if bold else 11, color=NAVY if bold else None)
    ws.column_dimensions["A"].width = 110

    # Data -------------------------------------------------------------------------------
    ws = wb.create_sheet("Data")
    cols = list(long.columns)
    ws.append(cols)
    for row in long.itertuples(index=False):
        ws.append(list(row))
    ref = f"A1:{get_column_letter(len(cols))}{len(long) + 1}"
    tbl = Table(displayName="MacroData", ref=ref)
    tbl.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(tbl)
    ws.freeze_panes = "A2"
    autosize(ws)

    # Peer comparison (formulas) ---------------------------------------------------------
    ws = wb.create_sheet("Peer_Comparison")
    countries = long[["country"]].drop_duplicates()["country"].tolist()
    countries = ["Algeria"] + [c for c in countries if c != "Algeria"]
    indicators = long[["indicator", "indicator_name", "unit"]].drop_duplicates().values.tolist()
    r = 1
    ws.cell(row=r, column=1, value="Period averages by country (live AVERAGEIFS formulas on the Data sheet)").font = Font(bold=True, size=13, color=NAVY)
    r += 2
    for code, name, unit in indicators:
        ws.cell(row=r, column=1, value=f"{name} ({unit})  [{code}]").font = Font(bold=True, color=NAVY)
        r += 1
        header(ws, r, ["Country"] + [p[0] for p in PERIODS])
        first = r + 1
        for cty in countries:
            r += 1
            ws.cell(row=r, column=1, value=cty)
            for j, (_, y0, y1) in enumerate(PERIODS, 2):
                f = (f'=IFERROR(ROUND(AVERAGEIFS(MacroData[value],MacroData[country],$A{r},'
                     f'MacroData[indicator],"{code}",MacroData[year],">={y0}",MacroData[year],"<={y1}"),1),"n/a")')
                ws.cell(row=r, column=j, value=f).number_format = "0.0"
        rng = f"B{first}:{get_column_letter(len(PERIODS) + 1)}{r}"
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="F8696B",
                                                          mid_type="percentile", mid_value=50, mid_color="FFFFFF",
                                                          end_type="max", end_color="63BE7B"))
        r += 2
    autosize(ws, {"A": 26})

    # Algeria profile + charts ----------------------------------------------------------
    ws = wb.create_sheet("Algeria_Profile")
    dza = long[long["iso3"] == "DZA"].pivot_table(index="year", columns="indicator", values="value").reset_index()
    order = ["year", "NGDP_RPCH", "PCPIPCH", "BCA_NGDPD", "GGXCNL_NGDP", "GGXWDG_NGDP"]
    labels = ["Year", "Real GDP growth (%)", "Inflation (%)", "Current account (% GDP)",
              "Fiscal balance (% GDP)", "Gross public debt (% GDP)"]
    dza = dza[order]
    header(ws, 1, labels)
    for i, row in enumerate(dza.itertuples(index=False), 2):
        for j, v in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=int(v) if j == 1 else round(float(v), 1))
            if row[0] >= 2026:
                c.fill = PROJ_FILL
    n = len(dza) + 1
    autosize(ws, {"A": 8})

    lc = LineChart()
    lc.title = "Algeria: growth, inflation and fiscal balance (2026+ = IMF projections)"
    lc.y_axis.title = "%"
    lc.x_axis.title = "Year"
    lc.height, lc.width = 9, 22
    for col in (2, 3, 5):
        lc.add_data(Reference(ws, min_col=col, min_row=1, max_row=n), titles_from_data=True)
    lc.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n))
    ws.add_chart(lc, "H2")

    bc = BarChart()
    bc.title = "Algeria: gross public debt (% of GDP)"
    bc.height, bc.width = 9, 22
    bc.add_data(Reference(ws, min_col=6, min_row=1, max_row=n), titles_from_data=True)
    bc.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n))
    bc.legend = None
    ws.add_chart(bc, "H21")

    # Validation -------------------------------------------------------------------------
    ws = wb.create_sheet("Validation")
    for i, line in enumerate((OUT / "validation_report.md").read_text(encoding="utf-8").splitlines(), 1):
        c = ws.cell(row=i, column=1, value=line.lstrip("# ").strip() if line.startswith("#") else line)
        if line.startswith("#"):
            c.font = Font(bold=True, color=NAVY, size=12)
    ws.column_dimensions["A"].width = 110

    wb.save(OUT / "MENA_Macro_Workbook.xlsx")
    print("Saved output/MENA_Macro_Workbook.xlsx")


if __name__ == "__main__":
    main()
