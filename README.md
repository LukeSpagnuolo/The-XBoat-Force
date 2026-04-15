# The-XBoat-Force

Install the dependency:

```bash
pip install -r requirements.txt
```

Read the TDMS file and print a summary:

```bash
python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms"
```

Read the CSV file and print a summary:

```bash
python read_tdms.py Force_3.csv
```

Export each TDMS group to CSV:

```bash
python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms" --export-csv exports/
```

Plot force from both files on the same chart:

```bash
python read_tdms.py "14042026_Dan Geneau_IMTP_121559.tdms" Force_3.csv --plot-force --plot-output force_plot.png
```

Spyder mode:

Open `read_tdms.py`, edit `PLOT_SERIES`, `PLOT_OUTPUT`, and `EXPORT_CSV_DIR` near the top of the file, then press Run. By default, Spyder will plot the body-weight-corrected resultant of `tdms_csv_exports/Sum.csv` columns `Fy` and `Fz` against `Force_3.csv` column `Force`.

By default, the plotted `Sum.csv` trace now uses the resultant magnitude of `Fy` and `Fz` after subtracting a hardcoded body weight of `883.881 N` from `Fz`. The trace is averaged in 20-sample blocks so it is downsampled from 1000 Hz to 50 Hz before plotting, Spyder overlays `Force_3.csv` `Angle` on a secondary y-axis, and Spyder shows the figure interactively instead of writing a PNG.