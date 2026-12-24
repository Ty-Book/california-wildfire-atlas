# HazardScope | US natural hazard screening

Run `python hazards.py` from the project root before opening **All hazards** on a fresh checkout. This downloads public FEMA county attributes only. No site coordinates or customer inputs leave the app for this refresh. The default-branch public refresh workflow also runs this command daily. Development branches do not receive scheduled snapshots.

- Browse any bundled county or select a saved property. Confirm the county for rounded or approximate locations.
- Compare counties within one hazard. Download the comparison CSV or a county and portfolio PDF or CSV. The portfolio counts sites, including multiple sites in one county. Never multiply county losses by site count.
- Source [FEMA National Risk Index](https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0). Release and successful retrieval time are separate. Scores compare community risk. Event counts can be fractional. Annualized frequency can represent days or events depending on hazard. Do not treat it as a probability. Expected annual loss includes modeled consequences beyond building damage.
- The refresh checks exact county and state matches, a single release, recognized ratings and metric ranges before replacing the snapshot. Missing values remain blank. Review future schema changes before adding fields. Run `python -m unittest test_hazards test_ember_updates` for regression checks.
- Property-level evidence, local history, alerts and existing specialist reports remain wildfire-focused. Existing EmberAtlas module names and configuration keys remain compatible.

EMBERATLAS — COMMERCIAL PROPERTY ACQUISITION & PORTFOLIO SCREENING

This package includes a SQLite database with 13,892 California fire-perimeter records from 1976–2025 and county boundaries. Historical databases and county snapshots are bundled; no wildfire history upload is required. The acquisition workflow accepts optional customer property CSVs.

ACQUISITION WORKFLOW

1. Open Acquisition screening, download the CSV template and add candidate properties.
2. Supply name and latitude/longitude, or a US street address. Optional building_value is a user-supplied building replacement value in USD, not the property market price; optional damage_pct defaults to an illustrative 30%.
3. Screen up to 1,000 rows / 1 MB at a time. Coordinates use local bundled county data. Explicitly opt in before sending address-only rows to the US Census geocoder (20 address-only rows maximum per run). A unique address match is approximate; check the input and mapped point.
4. Review relative FEMA county rating, score, unresolved and unrated records, and supplied-value totals. Export the screening CSV with provenance and data limitations. Invalid inputs can be downloaded separately.
5. Review and select candidate sites to save. Plan limits still apply (Preview/Starter 5, Professional 50, Enterprise 1,000). Open saved properties for optional footprint, sale, historical fire, hazard, weather and terrain checks. Imported non-California fire history is unknown until explicitly refreshed.
6. Compare saved sites or download individual property briefs. Illustrative damage scenarios are assumed damage × supplied building value. Unpriced sites are excluded from monetary totals. County scores are relative context, not parcel risk, a calibrated probability, underwriting guidance or a valuation.

Data provenance: https://hazards.fema.gov/nri/ (bundled county snapshot; exact release date not recorded). The screening timestamp refers to the processing time, not the source vintage. Coordinates, financial values, and addresses are session-only until a customer saves a reviewed record to the configured private workspace. Address lookup and optional detailed checks send inputs to third-party sources as disclosed in the app. Real customer data should only be entered after deployment privacy/security review.

COMMERCIAL PILOT AND DUE DILIGENCE

- Open Pilot demo to show a fictional multi-state portfolio; ratings are loaded from the bundled FEMA county snapshot at runtime, and unavailable matches remain unrated. No demo candidates are saved or customer data overwritten.
- Download the executive PDF and full CSV; the PDF includes the full portfolio aggregates plus up to 12 queue entries, not a complete site-by-site risk determination. The value calculator is an adjustable labor-cost what-if, not measured savings.
- After saving real candidate sites, open Due diligence. Filter attention items; record location, value, local hazard and follow-up review checks and notes. "Reviewed" requires all four checks but is a user attestation, not approval or proof of safety. Updates use the existing workspace save/revision system.
- A private workspace follows its existing sharing/access permissions. Review notes are excluded from executive PDF and review CSV but are included in saved workspace data, including existing authorized workspace/API access. No customer information goes into the demo.
- Set optional EMBER_PILOT_URL to an operator-approved HTTPS contact or booking page to expose a pilot request button; without it the demo uses existing plan and screening links. No new email, booking, pricing, payment or hosting service is activated.
- See SALES_PLAYBOOK.md for a prospect demo and pilot checklist.

PROPERTY REPORT CONDITIONS AND NATIONAL LOSS

Open Reports, select a property, then choose Prepare report with site conditions to query the configured data sources for any US state or DC. The report preview and PDF distinguish not-requested, unavailable and out-of-coverage fields. CAL FIRE local-zone classification is California-only; the configured NLCD land-cover layer omits Alaska and Hawaii. Terrain, NWS weather and drought are attempted regardless of state, but availability varies. Refresh readings before use, and optionally save them to an existing property. The report does not require opening Property analysis first. No data source request is made until you choose the check button; a report without live conditions is an explicit alternative.

The national dashboard displays the selected geography's FEMA wildfire expected annual loss in compact USD (e.g., billions) and the building-loss component separately. The bundled snapshot has 3,144 county-equivalent rows covering 50 states and DC; its release date is not recorded. These are modeled average annual loss amounts, not actual losses incurred this year.

TESTS: python -m unittest -v test_ember_screen test_ember_acquisition test_ember_commercial test_ember_sales test_ember_conditions
The tests use synthetic inputs; they do not validate the source data, live geocoder, account storage or full Streamlit deployment.

RUN IN VS CODE
1. Extract the ZIP.
2. In VS Code, choose File > Open Folder and select the extracted California_Wildfire_Atlas folder (the one containing wildfire_dashboard.py and requirements.txt).
3. Choose Terminal > New Terminal.
4. Install packages: python -m pip install -r requirements.txt
5. Start the app: python -m streamlit run wildfire_dashboard.py

WINDOWS ALTERNATIVE
Double-click run_app.bat in the extracted folder. It installs the dependencies and starts Streamlit.

The SQLite database must stay at data/california_wildfires_1976_2025.sqlite, and the county boundary file must stay at data/california_counties.geojson. Keep the data folder beside the app file.

FEATURES
- 50-year CAL FIRE/FRAP perimeter database, local and bundled as SQLite
- Interactive fire map with filters, charts, and searchable records
- County-by-month recurrence percentage map for upcoming calendar months, with a color legend and click-to-select county statistics
- Long-term / recent 10-year comparison and rising/falling county trend indicators
- Rolling five-year Brier-score backtest compared with a statewide seasonal baseline
- Annual perimeter-count and mapped-acreage trend projection for up to 10 years

COUNTY RISK METHOD AND LIMITS
For each county and calendar month, the risk tab estimates the historical frequency of at least one recorded perimeter centroid in that county-month-year. It smooths the 50-year and latest 10-year rates toward the statewide monthly average, then combines the long-term rate (65%) and recent rate (35%). It displays a percentage, years with a recorded event, and the recent rate change. The Brier score is lower-is-better and comes from an expanding-window test over the last five complete record years.

These percentages describe the recurrence of qualifying mapped-perimeter records, not the probability of every wildfire ignition. Records without an alarm date cannot contribute to month-specific calculations. The model has no future weather, wind, drought, fuel moisture, suppression, or land-use inputs. It is for classroom analysis and is not an operational forecast or emergency guidance.

The fire records come from CAL FIRE's Fire and Resource Assessment Program (FRAP) California Fire Perimeters Feature Service. The county outlines come from the U.S. Census Bureau TIGERweb State/County layer. Fire map points are perimeter centroids, not ignition locations. CAL FIRE notes the perimeter database can be incomplete, generalized, and subject to thresholds that vary across agencies and time.

Official sources:
CAL FIRE FRAP: https://www.fire.ca.gov/what-we-do/fire-resource-assessment-program/fire-perimeters
CAL FIRE feature service: https://services.arcgis.com/V6ZHFr6zdgNZuVG0/ArcGIS/rest/services/California_Fire_Perimeters/FeatureServer/0
Census TIGERweb counties: https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1

The optional build_database.py refreshes both official source datasets; an internet connection is required.


### Local hazard and national building valuation

Property analysis and prepared property PDFs now query the USFS 2023 Wildfire Hazard Potential categorical raster (270 m, underlying landscape circa 2020) and the NIFC InterAgencyFirePerimeterHistory polygons at the selected coordinates. County context and nearby origin frequencies remain separate. A missing class, no polygon intersection, or nonburnable raster code does not establish a safe structure. The historic perimeter archive is incomplete, and an intersection does not prove damage or the precise burn extent. [USFS metadata](https://doi.org/10.2737/RDS-2015-0047-4) · [NIFC layer](https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/InterAgencyFirePerimeterHistory_All_Years_View/FeatureServer/0).

The public [USACE NSI API](https://www.hec.usace.army.mil/confluence/nsi/technicalreferences/latest/api-reference-guide) is queried around precise property pins. Candidates are filtered to 50 m, displayed with modeled occupancy, total floor area, stories and cost, and require selecting and confirming the intended structure. Apply the documented `fullrep` value only when returned by the API, or use confirmed modeled total floor area with a construction rate. Older records may lack `fullrep`; the depreciated `val_struct` is never substituted. The 2026 NSI is a modeled inventory, not an assessor record or appraisal. Nationwide market/parcel sales are not claimed; LA County assessor sales remain separate. Optional RentCast requests additionally require explicit operator configuration `RENTCAST_ENABLE_PAID_LOOKUPS=yes`; no paid calls are required. Portfolio exports retain the value basis and local evidence when available.

If NSI is unavailable, the FEMA building footprint workflow remains usable: it queries mapped height and source imagery metadata and can suggest a story count for office, residential, apartment and hotel uses using explicit nominal floor-height assumptions. The user must confirm stories before applying height-assisted estimates. It does not guess floors for tall single-story occupancy types. The resulting building-only screening cost is not a sale value, local bid, verified appraisal, or insured amount.

### Bulk property analysis

Bulk property analysis accepts up to 1,000 coordinate or address rows, with address-only lookup in explicit batches of at most 20. Address matches are retained in-session between batches. Stage 2 uses explicit consent and processes at most 20 resolved sites per click (three concurrent site workers), continuing from completed results in the same session. It checks the USFS 2023 270 m WHP raster, NIFC historical perimeter polygons and FEMA USA Structures footprints. Duplicate exact pins share lookups but are flagged for independent review. Incomplete checks can be retried explicitly; older successful observations retained on failures have separate observation dates in the CSV. No background jobs or paid lookups. The workflow includes fictional public coordinate examples and a downloadable CSV of eight publicly listed business addresses with source URLs; those addresses are not verified property-hazard classifications.

Only a unique containing mapped footprint with a recognized occupancy benchmark generates a provisional construction scenario. A height-assisted story assumption is used for supported occupancies; otherwise a one-floor scenario is explicitly labeled. Nearby-only or overlapping footprints do not produce an estimate. Provisional costs are excluded from accepted value and scenario totals until individual review. CSV export retains unresolved/pending rows, source URLs, dates, evidence, match and construction assumptions, and review flags. Save selected results to the workspace within the existing plan limit; repeat imports can attach independently dated evidence to existing properties without overwriting confirmed values, reviews or full site conditions. Reports show bulk-only evidence versus full site-condition checks. Priorities are review queues, not property loss probabilities. 

### Commercial report expansion

Reports now generate a multi-section property assessment (executive summary, historical fire records and regional FEMA expected annual losses, site conditions, building-damage sensitivity, business interruption, mitigation action plan, and source appendix). Historical proximity and recent-decade counts use existing archived records when available; older saved national sites may need a history refresh. Values and data gaps remain explicit; unpriced properties may download a report. County/state/US modeled annual loss uses the existing FEMA snapshot, with nonmissing row counts; these amounts are not asset-level forecasts. Optional daily revenue, incremental expense and closure days are report-only user assumptions, not lost profit, insurance payouts or saved property data. The portfolio brief includes value coverage, local evidence coverage, concentration by state and largest five building inputs, and uniform damage stress tests. Private review notes remain excluded. No new paid lookups, external services or property risk probabilities are introduced.

### Automatic monitoring and data freshness

Open **Data freshness** to see source periods, successful check times, the last failed public sync, stale/pending states and refresh policies. Live Incidents and Alerts auto-refresh every ten minutes while open, and can be manually refreshed. A user may opt into an hourly weather/drought check for one saved site. Weather forecast periods and dated drought readings are retained separately from fixed dataset versions.

The daily public-source updater (`python ember_updates.py archive`) reads the NIFC WFIGS year-to-date incident service using bounded exact-ID requests, retains observed unique incident IDs by discovery year, and preserves old validated data if a source read fails. A second command (`python ember_updates.py nri`) validates the official FEMA NRI version, numeric/rating schema, coverage and exact county-code alignment before publishing a replacement overlay. Incompatible versions require review. Newer point records are presented as a separate historical-observation section in PDFs and **never** mixed into the fixed 1976–2025 California / 1992–2024 USFS recurrence estimates. The public GitHub Actions workflow schedules daily jobs and only commits public snapshots/status metadata. It uses the standard public-repo runner and does not send email, access private workspaces or call paid APIs. Actual successful runs are required before claiming fresh data.

For unattended private customer email, see OPERATIONS.md. The worker is prepared but requires configured private account storage, protected SMTP credentials, scheduling, operator enablement and dated customer opt-in. It is deliberately disabled by default.
