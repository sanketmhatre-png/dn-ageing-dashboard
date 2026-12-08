# DN Item Ageing Register

Static dashboard on GitHub Pages. A daily GitHub Actions workflow pulls the DN item-wise register from
Metabase and publishes it as plain (gzip-compressed) JSON files. This is an **internal, unlisted** tool:
the page is marked `noindex, nofollow` so search engines won't surface it, but anyone who has the URL can
open it with no login. Share the link only with the people who should see it.

## Setup
1. Settings → Secrets and variables → Actions → New repository secret:
   - `METABASE_USER` – Metabase login email (needs access to the ERP database)
   - `METABASE_PASSWORD` – its password
2. Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. Actions → **Refresh dashboard** → Run workflow. When it finishes, the site is at `https://<user>.github.io/<repo>/`.

The workflow then runs every day at 07:00 IST.
