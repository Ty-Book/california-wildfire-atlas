# EmberAtlas commercial pilot

## Positioning

**Screen commercial properties for wildfire-related due diligence, organize follow-up, and brief stakeholders using traceable public-data context.**

Focus on one initial buyer: regional commercial real estate developers/acquisition teams evaluating multiple locations. Interview property managers and industrial portfolio owners as secondary markets. Do not imply that customers already exist or that the product has been independently validated.

## Seven-minute demonstration

1. Open **Pilot demo**. Explain the sample assets and replacement costs are fictional and city-level pins do not represent actual buildings. County ratings are source-backed only when the bundled lookup succeeds.
2. Show the portfolio totals, missing values, county-level context, and unresolved information. Explain that higher county ratings justify more investigation, not an automatic rejection.
3. Download the executive PDF. Show how the summary and action items could be handed to an investment committee or risk manager.
4. Open **Acquisition screening**, show the CSV template, and explain coordinate screening versus optional Census address lookup.
5. In a separate authorized pilot workspace, demonstrate the **Due diligence** checklist, review state and full CSV export. Do not save a fictional portfolio in a prospect's existing workspace.
6. Ask how long their current screening takes. Adjust the workflow-value calculator using their assumptions. Disclose that this is a what-if calculation; there is no measured productivity result yet.
7. Ask whether the prospect will evaluate five public or explicitly authorized sites in a pilot, and arrange a follow-up conversation. If configured, the pilot button directs them to the operator-approved contact or booking page.

## Proposed evaluation

Agree on goals before a pilot. Use five sites that the customer is comfortable screening; ensure the deployment is private and permissions, data-source licensing, and access controls are reviewed before transferring confidential data.

| Pilot observation | Acceptance discussion |
| --- | --- |
| Address and coordinate matches | Can the customer verify each pin and intended parcel? Record mismatch rate. |
| County rating context | Does the reported source, scope and snapshot limitation meet the team's screening needs? |
| Missing values or hazard inputs | Did the workflow identify what needs manual verification? |
| Time per candidate | Compare timed baseline and pilot workflows. Record the actual difference rather than promising savings. |
| Executive brief | Does it support their recurring internal review? What information is missing? |
| Willingness to pay | Ask for explicit pilot-to-paid criteria and budget, rather than assuming the listed monthly prices are accepted. |

## Proposed plans (not market validated)

- Starter: $49/month, up to 5 saved properties.
- Professional: $199/month, up to 50 saved properties and view-only team sharing.
- Enterprise: $999/month, up to 1,000 saved properties, view-only team sharing, and read-only API when configured.

Actual subscription checkout and prices depend on verified Stripe configuration. Do not promise service levels, data updates, automated alerts, nationwide parcel-level ratings, appraisals, insurance discounts or guaranteed savings. In a preview deployment, sign-in, persistence, payments and email can be disabled. In a private deployment, verify authentication, team sharing, API and billing end-to-end.

## Release gate before accepting paid customers

- Test the full Streamlit application with the production-sized bundled data, including both demo and real workspaces.
- Document actual source release dates, data coverage, dataset terms and update methodology. The current FEMA snapshot release date is not recorded.
- Validate geocoding and county matching with representative locations; quantify errors, and retain unmatched results.
- Test authorization and revocation, exports, isolation between accounts, recovery, billing configuration, data retention and privacy disclosures.
- Test incident alert delivery and monitoring if advertised; no emergency-alert guarantee.
- Confirm pilot contact/booking destination, support process, and subscription cancellation/refund terms.
- Do not deploy, merge, activate payments, or send sales emails until the operator approves and the relevant configuration is ready.
