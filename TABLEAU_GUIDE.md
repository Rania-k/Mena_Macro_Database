# Building the Tableau Public dashboard (about 1–2 hours)

Tableau Public is free: sign up at public.tableau.com and install **Tableau Public Desktop** (Mac or Windows).

## 1. Connect the data
Open Tableau Public > Connect > **Text file** > `output/mena_macro_long.csv`.
Check the types: `year` = Number (whole), `value` = Number (decimal), everything else = String.

## 2. Sheet "Trend": one indicator over time, all countries
1. Drag `year` to Columns (right-click it > Dimension, then Continuous).
2. Drag `value` to Rows.
3. Drag `country` to Color.
4. Drag `indicator_name` to Filters > select one > right-click the filter > Show Filter, set it to **Single value (dropdown)**.
5. Drag `status` to Line style (Marks card > Detail, then Path) so projections show as dashed lines.
6. Title: "MENA macro trends: <indicator> (IMF WEO; dashed = projections)".

## 3. Sheet "Algeria vs peers": bar chart of period averages
1. Create a calculated field **Period**:
   ```
   IF [year] <= 2014 THEN "2010-14"
   ELSEIF [year] <= 2019 THEN "2015-19"
   ELSEIF [year] <= 2025 THEN "2020-25"
   ELSE "2026-31 (proj.)" END
   ```
2. Filter `year` to 2010–2031.
3. Columns: `Period`, then `country`. Rows: AVG(`value`). Color: `country` (make Algeria a strong colour, peers grey).
4. Use the same `indicator_name` filter (right-click filter > Apply to Worksheets > All using this data source).

## 4. Sheet "Heat map": latest outturn year
Rows: `country`; Columns: `indicator_name`; Filter `year` = 2025; Color and Label: AVG(`value`).

## 5. Dashboard
New Dashboard (1200 x 800). Put "Trend" on top, "Algeria vs peers" and "Heat map" below,
the indicator dropdown on the right. Add a text box: *Source: IMF World Economic Outlook via IMF DataMapper API.
Built with an automated Python + SQLite pipeline (github link).*

## 6. Publish
File > Save to Tableau Public. Copy the link into the repo README and your CV (Projects section).
