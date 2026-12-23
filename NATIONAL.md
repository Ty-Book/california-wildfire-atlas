# United States coverage

Use the dashboard to filter FEMA county wildfire risk, export the current county table or open Business prospects. The national registry lists EPA facility records, including former facilities, government sites and multiple locations of the same organization. It does not establish company ownership, current occupancy or a planned construction project. Always check the address and pin. The original California directory remains separate to avoid adding overlapping inventories.

## Database access

The packaged United States index covers all 50 states and DC. The December 2026 build counted 5,394,236 state and registry ID pairs. 4,270,619 have US-range coordinates. 4,727,499 have county wildfire scores. Some facility coordinates are approximate and some reporting programs omit location or industry. A state lookup fetches the corresponding public EPA ZIP once and indexes it with SQLite. The default cache is temporary. Refreshed EPA files may differ from the snapshot. The first large-state load can take a minute or longer. No API key is required. The table, map and CSV page size is 2,500. Use a more specific filter for crowded maps.

For persistent installs set EMBER_FACILITY_DIR to a writable directory on a private volume and prefetch the state files with Python 3.12 and the app dependencies.

```sh
python us_registry.py --states WA OR CO
python us_registry.py --refresh --manifest data/national_registry.csv
```

The second command rebuilds every state from EPA and updates summary counts. Do not commit individual state databases to Git. If you have the full standalone SQLite archive, extract it to a private host path. Set EMBER_US_DATABASE to the absolute path of EmberAtlas.sqlite and restart the app. The additional All states directory option then searches across states and works without downloading EPA files. The SQLite file has a prospects view, facilities, stations and county_risk tables. County economic losses repeat on every linked record and must never be summed across facility rows.

## Data sources

- [EPA FRS single-file downloads](https://www.epa.gov/frs/epa-frs-facilities-state-single-file-csv-download). One record per state and registry ID. No owner or contact fields are ingested. Missing or invalid county codes are filled by point-in-polygon when possible. Unmatched code 00000 remains searchable. The index retains source errors and some records may share coordinates.
- [FEMA National Risk Index](https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0) joined to [2024 Census cartographic boundaries](https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_county_500k.zip) for 3,144 county equivalents. Scores are relative, not probabilities. County assignment uses simplified boundaries and can be inaccurate near borders. Annual loss fields are modeled county aggregates in dollars.
- [US Forest Service FPA FOD](https://apps.fs.usda.gov/ArcX/rest/services/EDW/EDW_FireOccurrenceCurrentEdition_01/MapServer/0). Non-California site lookups send coordinates to the service and retrieve nearby fire origins from the 1992–2024 period. The national catalog contains 2,661,383 records at verification time. The offline package does not contain this event feed. Five-mile percentages are historical frequencies over 33 years. Reporting quality and point precision vary. Use Refresh US fire history to check saved sites again.
- [USGS fire and EMS stations](https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/16). 51,863 named points in the 50 states and DC after filtering. Distance measures straight-line proximity only.
- California retains the prior FRAP perimeter-based 1976–2025 analysis and its own station inventory. California estimates have different definitions, dates and scales. Do not rank the two series together.
- National incident checks use WFIGS and remain informational only. Optional land cover uses the contiguous US layer. Parcel-level fire zones and the county sales integration are still specific to California and LA County respectively. Outside California a county rating is not a parcel hazard designation. Any automatic building value is an editable screening estimate. Data providers may be unavailable. Check usage rights and commercial terms before production.

The optional login, payment and alert configuration remains in OPERATIONS.md. Credentialed services are not activated by this update.
