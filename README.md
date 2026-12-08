# ViaBTC Observer Monitor

GitHub Actions + Python Playwright collector + GitHub Pages dashboard.

## Required environment secret

Create a GitHub Environment named `VIABTC_OBSERVER_URL`, then add an Environment secret:
- Name: `VIABTC_OBSERVER_URL`
- Value: the complete ViaBTC Observer URL

The workflow's `collect` job targets that environment.

## Enable Pages

Repository Settings → Pages → Build and deployment → Source: GitHub Actions.

## Run

Actions → ViaBTC Observer Monitor → Run workflow.

The schedule is every 5 minutes. The browser dashboard polls the generated `data.json` every 30 seconds, but data only changes after the next successful Actions run.

## Important

This project captures JSON/XHR/Fetch responses and visible page text loaded by the Observer page. It does not assume the Observer share link is an official API key. The first run is a diagnostic: check the Actions log and dashboard to confirm which fields ViaBTC actually exposes. No metric is fabricated.
