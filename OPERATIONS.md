# EmberAtlas deployment

The public Streamlit entry point remains `wildfire_dashboard.py` on `main`. Use Python 3.12. The directory and data files in this repository are public. Keep customer information, credentials and paid data outside Git.

## Preview

```sh
python -m pip install -r requirements.txt
python -m streamlit run wildfire_dashboard.py
```

The preview requires no keys. Open **Property analysis → Example sites → Santa Rosa** for a walkthrough. Run the optional site checks, enter a replacement value and a damage assumption, save the property and open **Reports**. Add another site to compare. The browser session holds demo data. Anyone can see the directory in preview mode. Use public examples only.

## Private deployment

Use a separate private deployment for customers. Set `EMBER_MODE=private` in the hosting environment before sharing it. Restrict administrative access to the deployment and use an authenticated database with backups and a dedicated database role. The app creates four tables on first sign-in. Use a trusted OIDC provider that returns email, email_verified, issuer, subject and expiry. Restrict registrations at the provider if needed. Follow [Streamlit authentication setup](https://docs.streamlit.io/develop/api-reference/user/st.login) and register the exact callback URL. Store secrets in your host's secret manager. On Streamlit the following root-level settings belong above the auth section.

```toml
EMBER_MODE = "private"
DATABASE_URL = "postgresql://ROLE:PASSWORD@HOST:5432/DATABASE"
APP_URL = "https://YOUR-HOST"
ADMIN_EMAILS = "verified-owner@example.com"
[auth]
redirect_uri = "https://YOUR-HOST/oauth2callback"
cookie_secret = "GENERATE_A_LONG_RANDOM_SECRET"
client_id = "OIDC_CLIENT_ID"
client_secret = "OIDC_CLIENT_SECRET"
server_metadata_url = "https://YOUR-ISSUER/.well-known/openid-configuration"
```

Do not commit a populated secrets file. Sign in as two separate test accounts. Confirm site separation, sign-out and admin-only directory navigation, including direct page access. This navigation does not protect the public repository's underlying records. Migrate proprietary leads to a separate private datastore before using them.

## Billing and team access

Use Stripe test mode first. Set root secrets STRIPE_SECRET_KEY and STRIPE_STARTER_PRICE, STRIPE_PROFESSIONAL_PRICE, STRIPE_ENTERPRISE_PRICE to Stripe's recurring price IDs. STRIPE_REPORT_PRICE is a one-time price. Set actual prices and currency in Stripe and align the illustrative USD labels in ember_ui.py. Enable the hosted billing portal for changes and cancellations. See [Stripe Checkout](https://docs.stripe.com/payments/checkout) and [the customer portal](https://docs.stripe.com/customer-management). The app checks active subscriptions server-side at login and periodically on interaction. Keep the verified Checkout return URL until a one-time report is unlocked. The entitlement is for the saved site ID. Deleting the site removes access. Add payment event reconciliation for interrupted returns, duplicate purchases, refunds and disputes before accepting live payments.

Separate workspaces support 5, 50 and 1,000 saved sites on Starter, Professional and Enterprise. Preview allows five. Paid plans include report access. No search metering is enforced. Professional and Enterprise owners can share read-only summaries including property names and values with verified emails under Account. Review addresses before sharing. Revoking access cannot retract previously viewed information.

For the optional Enterprise API, install api-requirements.txt on a separate server with the same DATABASE_URL and Stripe configuration. Run `uvicorn ember_api:app --host 127.0.0.1 --port 8000` behind a TLS proxy with rate limits. Set EMBER_API_URL in Streamlit to the public HTTPS origin. Generate a token in Account, then use GET /v1/properties with an Authorization bearer token. This endpoint returns the owner's saved inputs and saved condition snapshots. Never log bearer headers or share account keys.

## Alerts

Live Incidents and Alerts refresh every ten minutes while an active browser session views the page; no unattended browser polling guarantee. The opt-in hourly weather/drought panel sends only the selected saved pin to the disclosed public services, caches readings for one hour and does not save them to the property.

For unattended **private** email monitoring, first configure the verified account database and SMTP. Schedule `python ember_monitor.py --deliver` every ten minutes on the existing private host (do not put customer records or credentials in public GitHub). Set DATABASE_URL, APP_URL, SMTP_HOST, SMTP_PORT (465), SMTP_USER, SMTP_PASSWORD and SMTP_FROM in the protected worker environment. Set ENABLE_MONITOR_WORKER=yes and ENABLE_EMAIL=yes on the worker and app only after account/SMTP tests and explicit operator approval. The default invocation is a no-send dry run. Customers must separately opt in in Alerts; old opt-ins without a timestamp must be reconfirmed. The worker checks reported discovery dates after opt-in, rechecks account preference and actual saved site before sending, deduplicates notices by account/property/incident, retries failed sends, caps messages at 25 per run and stores a heartbeat. SMTP success followed by database commit failure can still cause a retry; delivery is not guaranteed. Monitor failures, alert latency, opt-out, and database backup. Example cron: `*/10 * * * * cd /path/to/emberatlas && /path/to/venv/bin/python ember_monitor.py --deliver` (private operator configuration; not activated by this repository). No emails are sent by the public refresh workflow. No evacuation guidance or guaranteed service.

### Public data maintenance
`public-data-refresh.yml` is intended for a public repository on a standard GitHub-hosted runner, with zero external paid lookups. It captures WFIGS year-to-date records daily and validates FEMA county releases using the exact bundled county IDs and one source version. Only `data/ember_updates/` files are committed. The jobs are best effort, may be delayed, and do not run indefinitely if Actions becomes disabled. A failed or incompatible source preserves the last validated snapshot and surfaces failure status on Data freshness. Current-year observations are deduplicated and carried forward by year; absent observations remain archived, not active. They supplement the fixed historical models; they do not make old models current or establish all fires were observed. The first successful archive and latest capture date are shown. If automated workflow installation is unavailable, run `python ember_updates.py archive` and `python ember_updates.py nri` manually from a copy with the bundled data files, then review and commit only validated public output. Do not upload any customer data.

## Coverage and release checks

- Historical fire centers come from the existing CAL FIRE / FRAP snapshot, 1976–2025. County recurrence uses a smoothed 65/35 mix of full history and the last decade. The nearby percentage counts distinct years with a center within five miles divided by fifty. Neither quantity is a parcel burn probability. Inspect historical backtesting in Risk explorer.
- 60,010 business and project records cover all 58 counties with uneven sampling and possible overlaps. The inventory includes LA registrations, USDA SNAP locations, a licensed Alpine store and four reviewed sites. Some coordinates are intentionally rounded. Confirm addresses before decisions.
- data/stations.csv is a snapshot of 3,173 California points from [USGS National Map Fire Stations/EMS Stations](https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/16), queried December 2026. Check for updates using STATE='CA' and paginate all records. Distance is straight-line. Staffing, access and travel time are unknown.
- Address text goes to [US Census](https://geocoding.geo.census.gov/). Optional lookups send coordinates or tile requests to NWS, MRLC, AWS and ArcGIS. CARTO supplies basemaps. The 2021 NLCD display palette is sampled in a 600 m square. Recheck palette and coverage before release. Terrain Tiles are attributed to Mapzen and [underlying providers](https://github.com/tilezen/joerd/blob/master/docs/attribution.md). Verify commercial rights and quotas for each data and map provider. Fire hazard queries use local recommendations and state layers. Check adopted maps locally.
- Incident points use [NIFC WFIGS](https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Incident_Locations_Current/FeatureServer). Check the timestamp and official local sources. Weather and drought readings are snapshots. Missing results cannot establish safety.
- Test portfolio access, PDF output, checkout, cancellations, refunds, load, backup restoration and alert delivery in staging. Establish retention, deletion, privacy and sales terms, and commission independent model validation before selling decision support. No paid hosting, external monitoring or service-level agreement is included here.
