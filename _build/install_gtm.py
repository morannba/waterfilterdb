#!/usr/bin/env python3
"""Install the WaterFilterDB Google Tag Manager container in every static HTML page."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "GTM-WJLNPS5L"

HEAD_SNIPPET = """<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src='https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);})(window,document,'script','dataLayer','GTM-WJLNPS5L');</script>"""
BODY_SNIPPET = """<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=GTM-WJLNPS5L" height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>"""
VERIFICATION = '<meta name="google-site-verification" content="NH1l3OArA3NaPFQfxw2TNYu-IKyJOjhCTLdNKMpyAWI" />'

changed = 0
for path in ROOT.rglob("*.html"):
    if ".git" in path.parts:
        continue
    original = path.read_text(encoding="utf-8")
    updated = original

    # Remove any previous implementation of this container, then insert one canonical GTM snippet.
    updated = re.sub(
        r"<script\b(?=[^>]*" + re.escape(CONTAINER) + r")[^>]*>.*?</script>",
        "",
        updated,
        flags=re.IGNORECASE | re.DOTALL,
    )
    updated = re.sub(
        r"<script\b[^>]*>.*?" + re.escape(CONTAINER) + r".*?</script>",
        "",
        updated,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Remove the temporary gtag bootstrap that was added alongside the homepage-only tag.
    updated = re.sub(
        r"<script>\s*window\.dataLayer\s*=\s*window\.dataLayer\s*\|\|\s*\[\];\s*"
        r"function gtag\(\)\{dataLayer\.push\(arguments\);\}\s*"
        r"gtag\('js',\s*new Date\(\)\);\s*</script>",
        "",
        updated,
        flags=re.DOTALL,
    )
    updated = re.sub(
        r"<noscript>\s*<iframe[^>]*ns\.html\?id=" + re.escape(CONTAINER) + r".*?</noscript>",
        "",
        updated,
        flags=re.IGNORECASE | re.DOTALL,
    )

    head_match = re.search(r"<head[^>]*>", updated, flags=re.IGNORECASE)
    if head_match:
        updated = updated[:head_match.end()] + "\n" + HEAD_SNIPPET + updated[head_match.end():]
    else:
        updated = HEAD_SNIPPET + updated

    body_match = re.search(r"<body[^>]*>", updated, flags=re.IGNORECASE)
    if body_match:
        updated = updated[:body_match.end()] + BODY_SNIPPET + updated[body_match.end():]
    elif "</title>" in updated:
        updated = updated.replace("</title>", "</title>" + BODY_SNIPPET, 1)

    if path.relative_to(ROOT).as_posix() == "index.html" and VERIFICATION not in updated:
        updated = updated.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + VERIFICATION, 1)

    if updated != original:
        path.write_text(updated, encoding="utf-8")
        changed += 1

print(f"Installed {CONTAINER} in {changed} HTML files.")
