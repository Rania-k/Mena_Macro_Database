# MENA Macro Database & Dashboard

An automated pipeline that **extracts** IMF World Economic Outlook data for Algeria and five MENA peers
(Morocco, Tunisia, Egypt, Saudi Arabia, UAE), **loads** it into a versioned SQLite database,
**validates** it, and **exports** analysis-ready files for Excel and Tableau.

It mirrors routine research-analyst work: maintaining macro databases, transferring data from external
sources into in-house systems, and making sure the numbers are right before economists use them.

## Live dashboard: MENA Macro Monitor (Tableau Public)
**[Open the dashboard](https://public.tableau.com/app/profile/rania.kh2715/viz/MENAMacroMonitor/MENAMacromonitor)**

Built in Tableau Public from `output/mena_macro_long.csv`:
- KPI tiles for Algeria: gross public debt, inflation and real GDP growth
- Real GDP growth over time with annotations for the 2009 global financial crisis, the 2014–15 oil-price collapse and 2020 COVID-19
- Growth ranking of the six economies with an average reference line
- Map of the region, with filter and highlight actions linking all views

## Indicators (annual, 2000–2031; 2026 onward are IMF projections)
| Code | Indicator | Unit |
|---|---|---|
| NGDP_RPCH | Real GDP growth | % change |
| PCPIPCH | Inflation, average consumer prices | % change |
| BCA_NGDPD | Current account balance | % of GDP |
| GGXCNL_NGDP | General government net lending/borrowing (fiscal balance) | % of GDP |
| GGXWDG_NGDP | General government gross debt | % of GDP |

## Run
```bash
python build_database.py      # downloads the latest data from the IMF (add --offline to use saved files)
python make_excel.py          # builds the Excel workbook
```

## Design
- **Raw layer**: every API reply is saved unchanged in `../data/raw/`, so every number is traceable.
- **Database** (`output/mena_macro.db`): tables `countries`, `indicators`, `observations`, `load_log`, and a
  `latest` view. Each run is stored as a new *vintage*, so revisions between WEO releases are kept and reported.
- **Validation** (`output/validation_report.md`): duplicate keys, coverage gaps, values outside plausible
  ranges, and year-on-year jumps larger than 3 standard deviations (flagged for review, not deleted).
- **Exports**: `mena_macro_long.csv` (Tableau), `mena_macro_wide.csv`, `MENA_Macro_Workbook.xlsx`
  (Excel Table, AVERAGEIFS peer comparison with conditional formatting, Algeria charts, validation sheet).

## Example query
```sql
SELECT year, value FROM latest WHERE iso3 = 'DZA' AND indicator = 'GGXWDG_NGDP' ORDER BY year;
```

## Limitations
- WEO country data follow national definitions (e.g. Egypt reports on a fiscal-year basis), so peer comparisons are indicative.
- The projection flag uses 2026 as the first projection year for all countries; for some, 2025 is still an estimate.
