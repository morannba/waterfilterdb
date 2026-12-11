# Blog article specs

One JSON file per article, rendered by `build_site.py` to `/blog/<slug>/` (plus `/blog/`, sitemap-blog.xml, home + nav links).
Only `"status": "published"` files are built; use `"draft"` for work in progress.

Fields: slug, status, date_published, date_modified (optional, drives sitemap lastmod), title (<title>), h1, crumb,
description, lede, body (HTML), faq [{q, a}], sources [[label, url]], link_from (where data pages show a "Related guide" box):
`contaminant:<slug>`, `type:<slug>`, `brand:<Brand name>`, `water` (every utility + state page), `water:<ST>`.

Numbers that come from the data must use tokens, so they stay right after a data rebuild:
- `[[stat NAME]]` – see STATS in build_site.py (n_over, n_systems, n_fridge_pfas, std_053 ...)
- `[[products claim="total-pfas,pfoa" type="pitcher,faucet" match="brita" us="1" limit="10" show_type="0"]]` – ranked table
- `[[systems limit="25" state="TX"]]` – largest systems at/above the PFOA/PFOS limit
- `[[states limit="15"]]` – states by count of systems above the limit
- `[[search]]` – city/ZIP/filter search box
- `[[quote context="..." title="..." sub="..."]]` – Web3Forms lead form (whole-house / RO quotes)

Workflow: Claude picks topics (KWFinder US volumes + GSC), drafts or polishes, fact-checks every external claim against a source
listed in `sources`, sets published, rebuilds the site, and bumps nothing else (other pages keep `--lastmod`).
