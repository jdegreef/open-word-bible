# Bots and crawlers

What reaches openwordbible.org and api.openwordbible.org that is not a
reader, and what each layer does about it. Search engines and AI answer
tools are welcome (robots.txt names them): visibility in both matters more
than the bandwidth they use, so nothing here blocks them.

## What costs what

- **The static site (Render).** Every response is billed outbound
  bandwidth ($0.15 a GB past the plan's allowance, December 2026). A
  crawler that fetches every chapter, verse and word page in every language
  costs bandwidth, not speed: Render's CDN serves the files. Render has no
  bot rules or request logs for a static site.
- **The API (owb-api, Render, 2 workers x 4 threads).** This is what bots
  can slow. Outsiders are kept out by `config/access.py` (Origin allowlist,
  `OWB_API_KEYS`), but a script can fake an Origin, so the throttles
  (search: `DEFAULT_THROTTLE_RATES`, sign-in limits in `accounts/`) bound
  it. Pages call the API only when a reader searches, signs in or sends
  something, so crawlers that run scripts do not reach it by reading pages.

## Layers

1. **robots.txt** (`build_site.robots_txt`): search engines and AI tools
   allowed; SEO tools' crawlers (`SEO_TOOL_CRAWLERS`), which bring no
   readers, asked to stay out. Only polite bots obey it.
2. **Cloudflare in front** (docs/cloudflare.md): files served with no
   bandwidth bill, and free bot controls for the ones that ignore
   robots.txt. Suggested, in this order:
   - Security > Analytics first, to see which agents and countries use the
     most requests before blocking anything.
   - A custom WAF rule that blocks the user agents found abusing the site,
     with `not cf.client.bot` so verified search and AI crawlers pass.
   - If api.openwordbible.org is proxied too, the free rate-limiting rule
     on `/api/search` and `/api/auth/`.
   - Leave "Block AI bots" and AI Labyrinth off: they would hide the site
     from AI answers. Bot Fight Mode covers the whole domain and cannot be
     skipped by a rule on the free plan, so test it before relying on it.
3. **The API's throttles**: the last line, per visitor address.
