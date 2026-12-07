# Grid Dashboard

A live dashboard showing how clean Great Britain's electricity is. It has four cards:

- **Right now**: the current half-hour generation mix and its low-carbon share.
- **Last month**: the average low-carbon share, with one dot per day.
- **Rolling 12 months**: the average low-carbon share, with one dot per month.
- **Carbon intensity**: live gCO₂/kWh against the 30-day average.

## How it works

- `index.html` is the whole page. It reads the live figures in the browser straight from the [Carbon Intensity API](https://carbonintensity.org.uk/).
- `build_summary.py` builds the history in `data/summary.json`. It uses only the Python standard library.
- `.github/workflows/update-data.yml` runs the script every day and commits the updated file. You can also start it by hand from the Actions tab.

The site is served by GitHub Pages from the root of `main`.

Data comes from the Carbon Intensity API (NESO) under the CC BY 4.0 licence.
