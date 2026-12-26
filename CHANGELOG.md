# Changelog

All notable changes are recorded here. This project follows
Semantic Versioning.

## [0.22.7] - 2026-12-26

### Changed

- Add Codex setup, guest verification and bilingual shopping examples to the quick start. Keep advanced configuration available on demand.

### Fixed

- Give local users the complete uvx sign-in command when a session is missing or expires. Detect a missing login extra before opening a browser profile.
- Direct users of an external session snapshot to the program that manages their sign-in.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.22.6. Saved sessions and server configuration are unchanged.

## [0.22.6] - 2026-12-26

### Changed

- Explain how the account owner signs in on a shared server and what sharing a basket allows.

### Upgrade

- Action required: none.
- Rollback: compatible with v0.22.5. No runtime changes.

## [0.22.5] - 2026-12-26

### Changed

- Open the Cursor or VS Code installer from either language guide, or use the manual configuration.
- See how the basket reports a stock limit when fewer items are available than requested.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.22.4. Saved files are unchanged.

## [0.22.4] - 2026-12-26

### Changed

- Try a first search without an HKTVmall account using the English or Traditional Chinese quick start.
- See how to compare pack sizes, what the assistant can change and how saved sessions are refreshed.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.22.3. Saved files are unchanged.

## [0.22.3] - 2026-12-23

### Changed

- Examples in the documentation, comments and tests are invented ones. Nothing else changes.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.22.2; saved files are unchanged.

## [0.22.2] - 2026-12-23

### Security

- dnspython 2.9.2 and opentelemetry-api 1.46.2: both older versions could be slowed down by crafted input.

### Fixed

- `hktv_usual_items` (0.22.0) counted unlike products of a no-name brand as one, when all gave "1pcs" as their size. Listings count together only when they share a category and state a real pack size.
- `bought_before` leaves out a past purchase from another department that only has the word in its name ("butter knife" for "butter").

### Upgrade

- Action required: None.
- Rollback: compatible with 0.22.1; saved files are unchanged.

## [0.22.1] - 2026-12-23

### Fixed

- Trying a sign-in again while another one is open no longer uses up the link: it keeps working once the other sign-in has ended.

### Upgrade

- Action required: None.
- Rollback: compatible with the previous version.

## [0.22.0] - 2026-12-23

### Changed

- `bought_before` leaves out what only matches loosely (a soap for "butter"): a past purchase has to share a category with the best matches or be named as asked. Those named as asked come first, then the most often bought.
- `hktv_usual_items` counts the listings of one brand and pack size together towards `min_orders`, and once towards `limit`. A product bought once each from four sellers now appears, and several flavours of one brand no longer push out another product. `limit` therefore counts products, not listings; an answer has at most 100 listings.

### Added

- A search says in `notes` when none of the products shown is named as asked (`check_titles`), as when "firm tofu" finds cat litter, and when past purchases could not be looked up (`past_purchases_unavailable`).
- `evals/live_search.py`: sixty everyday searches against the real HKTVmall as a guest, which fail when "cheapest" is not the cheapest.

### Fixed

- `sort="unit_price"` missed the cheapest product when HKTVmall listed it under several categories, because only the first was read.
- `sort="unit_price"` dropped products named as asked when there were only one or two of them and the best matches were something else. They now decide what is compared. One product alone is no longer called the cheapest (`not_compared`).
- `hktv_update_cart` counted items it cannot add (sold out, shop closed) towards the HK$1,500 and 15-piece checks and asked about them.
- `hktv_update_cart` could raise a line without a known price, or beside an item with a negative one, past the HK$1,500 check without asking. Such an item is now rejected (`no_price`).
- A malformed stock state from HKTVmall costs the stock state, not the whole call.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.21.0; saved files are unchanged.

## [0.21.0] - 2026-12-22

### Changed

- Search looks for what the account bought before by itself, in the same request, and lists it in `bought_before` with `times_bought`. HKTVmall ranks most usual products far down, so marking and moving up what was among its best matches (0.20.0) rarely found them. Both lists together stay within 100 products per call. `products` keeps HKTVmall's order.
- Order pages already read are reused while the order list is unchanged, so `hktv_usual_items` and `hktv_recent_orders` do not read the whole list again for a repeated question.

### Fixed

- Orders with the status `error`, checkouts that did not go through, no longer count as purchases in `hktv_usual_items`.
- An order that completed while the order list was being read could be counted twice and hide another one. The list is now read again, and a list that keeps moving is a retryable error.
- An order list that comes incomplete is said in `notes` (`orders_missing`) instead of ending the history early without a word.
- A malformed price list from HKTVmall costs the list price, not the whole search.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.20.0; saved files are unchanged.

## [0.20.0] - 2026-12-22

### Changed

- `sort="unit_price"` compares products whose name or brand has every word asked for. When fewer than three of those can be compared it uses all matches and says so (`loose_match`), and a cheaper product never hides the one that was named. When nothing states a comparable size, the normal results are returned with a note (`not_compared`) instead of an empty list.
- `hktv_usual_items` looks at the 60 newest orders by default (was 30).
- The tool text for `confirmed` says the person must have named or agreed to the quantity or value.

### Added

- Search marks what the account bought before (`times_bought`) and lists it first when it fits what was asked. Only callers who may read the order history get this, only for the account signed in now; it uses orders already read and costs no request. Orders kept by an older version count after the next history call.
- `hktv_usual_items` puts listings of one brand and pack size next to each other, says on how many orders any of them were (`orders_with_this_brand_and_pack`) and ranks by that, so a product bought from several sellers is not hidden. Each listing keeps its own counts.
- `hktv_recent_orders` says when different products share an English title, because two flavours can differ in the Chinese name only.
- `evals/`: 18 shopping conversations with a real model and a made-up shop, to run before a release.

### Fixed

- A search HKTVmall failed is asked again at once, then after 1 and 2.5 seconds: three retries instead of two, and usually faster.
- A malformed pack size from HKTVmall costs the unit price, not the whole search.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.19.1; the order cache gains a digest of each order's account and whether it was cancelled, which older versions ignore.

## [0.19.1] - 2026-12-22

### Fixed

- Move to signin-window 1.0: a sign-in is no longer lost when a reply is lost, or blocked when the server restarts during it.
- The login service cancels a sign-in window that nobody has followed for two minutes, so a crash no longer blocks the next sign-in until the time limit.

### Upgrade

- Action required: None.
- Rollback: compatible with the previous version.

## [0.19.0] - 2026-12-22

### Added

- `hktv_usual_items`: what the account keeps buying, worked out from its order history, with today's price and stock, times ordered, usual quantity and usual days between orders. It needs the same order-history permission as `hktv_recent_orders`.
- `hktv_search` takes `sort="unit_price"`: the cheapest per 100 ml, 100 g or piece among up to 40 best matches of the same kind. `compared` says how many were compared.
- Products carry running multi-buy offers (`deal`), units sold (`sold`) and HKTVmall's own price comparison with two other supermarkets (`cheaper_at` in search, `other_supermarkets` in product details and cards).
- Unit prices for tablets, capsules, pods and sheets.

### Fixed

- A search HKTVmall failed to answer is no longer reported as "nothing found". Failed items are asked again, and one that keeps failing is marked `unavailable` with `total: null`. A failed product lookup now stops basket additions with a retryable error instead of rejecting them as `not_found`; removals and reductions still work.
- `hktv_get_products` and `hktv_show_products` return `upstream_error` when HKTVmall's search is down, instead of listing every product in `not_found`.
- The health check fails when search answers but finds nothing.
- Products nobody has rated no longer show a rating of 0.
- Descriptions and errors name other tools without the `hktv_` prefix, so they stay correct behind a gateway that renames tools.

### Upgrade

- Action required: None. Clients see the new tool and argument after refreshing their tool list.
- Rollback: compatible with 0.18.2; saved sessions, account controls, budgets and order caches are unchanged.

## [0.18.2] - 2026-12-12

### Fixed

- Open the application directly through ordinary single sign-on and keep it signed out after local logout until the user starts sign-in again.

### Upgrade

- Action required: None.
- Rollback: compatible with 0.18.1. Restore the preceding application and its locked dependencies together.

## [0.18.1] - 2026-11-29

### Fixed

- Upgrade `signin-window[automation,oidc]` to `>=0.17.1,<0.18` (and `account-connections` to `>=1.7.2,<2`) for 12-hour browser sessions, atomic per-state pending OIDC login tracking, and OIDC Back-Channel Logout (`/connections/backchannel-logout`).

### Upgrade

- Action required: None.
- Rollback: compatible with 0.18.0.

## [0.18.0] - 2026-11-27

### Changed

- Serve the browser home page at canonical root `/` using `signin-window` `0.15.0` (`BrowserAuth(..., home="/")`), while keeping OIDC (`/connections/login`, `/connections/callback`, `/connections/logout`) and POST action routes under `/connections/*`.
- Redirect legacy `GET /connections` and `GET /connections/` requests to `/` with `308 Permanent Redirect` (`Cache-Control: no-store`) and point post-action redirects and back links to `/`.

### Upgrade

- Action required: none. Existing Pocket ID client callbacks (`/connections/callback`) are unchanged; old `/connections/` bookmarks redirect automatically.
- Rollback: compatible with `v0.17.2`.

## [0.17.2] - 2026-11-27

### Changed

- Keep HTTP keep-alive connections open for 65 seconds in uvicorn (`timeout_keep_alive=65`) so reverse proxies can reuse idle upstream connections without closing races.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.17.1; saved sessions, account controls and configuration formats are unchanged.

## [0.17.1] - 2026-11-27

### Fixed

- Require `signin-window` 0.14.0. When a new sign-in is refused because an earlier one is still saving or has just completed, the earlier sign-in page keeps working instead of returning "not found".

### Upgrade

- Action required: none.
- Rollback: compatible with 0.17.0; saved sessions, account controls and configuration formats are unchanged.

## [0.17.0] - 2026-11-27

### Changed

- Rebuild the HKTVmall Connections pages on `signin-window` 0.13.0 with the shared component kit: a basket status card, account facts, and lists of people for shared accounts and access. Routes, forms, authorisation and sharing behaviour are unchanged.
- Show the optional app switcher when `SIGNIN_WINDOW_SUITE` is configured.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.11; saved sessions, account controls and configuration formats are unchanged.

## [0.16.11] - 2026-11-27

### Changed

- Remove custom 5-minute freshness gates and `?reauth=1` step-up links on Connections so ordinary valid browser sessions (>300s) can start, share, open `/connect/<id>`, and restart sign-in while preserving ordinary OIDC login, 401 expired-POST refusal without callback replay, owner binding, Origin, revision, and disconnect barriers.
- Cache Patchright Chromium layer ahead of login Python dependencies, mount BuildKit uv cache in Docker builds, and run offline `publish-public --check-head` in `make check`.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.10; saved sessions, account controls, and configuration formats are unchanged.

## [0.16.10] - 2026-11-24

### Changed

- Upgrade `signin-window` from 0.8.4 to 0.10.0 for mobile/desktop remote viewer improvements (scrollable noVNC container, Restart button, passkey notice, keyboard/paste/zoom ergonomics, and non-blocking sign-in completion handoff).
- Run the hosted login browser image (`Dockerfile.login`) on pinned Google Chrome stable (`158.0.8127.88-1`) with Mesa/Vulkan libraries and container-scoped SwiftShader WebGL, verified against Google Chrome's managed policy directory (`/etc/opt/chrome/policies/managed`), while retaining Patchright's Chromium for maintenance tasks and keeping local CLI launches free of SwiftShader.
- Remove the spoofed Android Pixel 9 User-Agent override on phone sign-in layouts and align the phone window size to `500x900` so HKTVmall sees Chrome's genuine browser identity.
- Show the active view layout (`mobile view` / `desktop view`) on `/connections/` and offer `Start new sign-in` alongside `Continue sign-in`, with fenced replacement teardown and rate-limit preservation.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.9; `signin-window` 0.10.0 adds `revocations` and `session_families` tables to the OIDC `browser-sessions` SQLite store while preserving `sessions`, account control records, and saved session blobs (`make rollback-check`).

## [0.16.9] - 2026-11-24

### Changed

- Trim MCP server `INSTRUCTIONS` (~3.0 KB to ~0.9 KB) to cut aggregate context bloat while preserving basket safety boundaries, `account_context` rules, product-card display guidance, and data invariants.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.8; saved sessions, account controls, and configuration formats are unchanged.

## [0.16.8] - 2026-11-18

### Fixed

- Accept the mobile home page's CSRF token when verifying a reconnected session. Account ownership and cart verification are still required.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.7. Saved sessions, account controls, and configuration formats are unchanged.

## [0.16.7] - 2026-11-18

### Fixed

- Show that cart access is being verified after reconnecting, and show Connected only after the new session can read the cart.
- Report cancelled or expired sign-in attempts as incomplete without replacing the saved session.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.6. Saved sessions, account controls, and configuration formats are unchanged.

## [0.16.6] - 2026-11-15

### Fixed

- Keep Linux maintenance diagnostics out of unsupported-platform tests.
- Make the source-build test for unavailable Git exercise the failure on Windows as well as POSIX systems.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.5; runtime behavior, saved sessions, connection controls and storage formats are unchanged.

## [0.16.5] - 2026-11-15

### Fixed

- Keep Linux maintenance imports out of unsupported-platform test collection while retaining portable reader and hosted sign-in coverage (7dfdfe3).

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.4; saved sessions, connection controls and storage formats are unchanged.

## [0.16.4] - 2026-11-15

### Fixed

- Use the compact mobile sign-in viewer with native keyboard input, Paste and Zoom (31c2d1b)
- Preserve editor focus while allowing touch controls to activate on WebKit (31c2d1b)

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.3; saved sessions, connection controls and storage formats are unchanged.

## [0.16.3] - 2026-11-14

### Fixed

- Require signin-window 0.8.2 for package installations, so an existing 0.8.1 installation cannot miss the mobile remote-input fix.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.2; saved sessions, account controls and storage formats are unchanged.

## [0.16.2] - 2026-11-14

### Fixed

- Use signin-window 0.8.2 so phone users can open a keyboard in remote sign-in and edits remain bound to their original viewer.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.1; saved sessions, connection controls and account state are unchanged.

## [0.16.1] - 2026-11-12

_Publishes the changes since the last public release, which the public mirror did not receive; the package is unchanged from 0.16.0._

### Upgrade

- Action required: none.
- Rollback: compatible with 0.16.0.

[0.16.1]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.16.1

## [0.16.0] - 2026-11-12

### Added

- Forward the host build identity to the shared Connections, authentication, relay and login-window pages, using signin-window 0.8 (#6)
- Embed the package version and full source revision in release artifacts, with an offline identity check before image promotion or PyPI upload (#6)
- Show the installed version and source revision in product cards, and attach that identity and a process instance to retained server, command, login service and maintenance diagnostics (#6)
- Report the product version through the native MCP handshake in both supported client modes (#6)

### Fixed

- Attribute human maintenance startup failures and refuse source builds with hidden Git-index inputs (#6)
- Refuse source builds whose sparse checkout or index flags hide package inputs from verification (#6)
- Preserve enclosing Rich console capture and recording while attributing diagnostics, and retain native sink-error handling and terminal rendering (#6)

### Upgrade

- Action required: none. Installs from Git and other builds from a clean checkout embed that commit; editable checkouts identify their source revision as `unknown`.
- Rollback: compatible with 0.15.8; no state format changes.

## [0.15.8] - 2026-11-03

### Fixed

- Identify the verified signed-in person on the Connections page.
- Use signin-window 0.7.1 for consistent mobile action widths, readable long labels and accessible checkbox touch targets.

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.7; preserve current credentials, connection controls and owner bindings.

[0.15.8]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.8

## [0.15.7] - 2026-11-02

### Fixed

- Show "Verify and connect" on the Connections page when the sign-in is not recent, and answer a stale Connect or Share with a "Confirm it's you" page, instead of a blocked redirect that ended in an empty 403 (signin-window-private#4).
- Explain refused Connections requests: an ended sign-in gets a 401 page with a sign-in link, and a cross-site or unauthorized request gets a 403 page saying nothing changed (signin-window-private#4).
- Keep the person signed in when a step-up is abandoned or cancelled, by updating signin-window to 0.6.0; a sign-in in progress during the upgrade must be started again (signin-window-private#4).
- Lay out the sharing rows on the Connections page so their controls no longer overlap the person's name (8e28677).

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.6.

[0.15.7]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.7


[0.15.7]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.7

## [0.15.6] - 2026-11-01

_Enforce patched authentication and MCP dependencies for pip installations._

### Security

- Enforce the patched dependency minima in published package requirements, including ordinary pip upgrades (#3).
- Prevent unauthorized access to transformed components and potential OAuth client-secret disclosure in affected MCP client wrappers by updating FastMCP to 4.1.2 (GHSA-7xgj-8392-5q4r, GHSA-vqqp-x5qm-5qp4; 6bae6cd).
- Reject oversized signed tokens before allocating their segments to prevent memory exhaustion by updating joserfc to 1.7.6 (GHSA-9pg5-8c7x-5hfx; 6bae6cd).

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.5. Versions before 0.15.5 retain the security advisories.

[0.15.6]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.6

## [0.15.5] - 2026-11-01

_Security: upgrade from 0.15.4 for patched authentication and MCP dependencies._

### Security

- Prevent unauthorized access to transformed components and potential OAuth client-secret disclosure in affected MCP client wrappers by updating FastMCP to 4.1.2 (GHSA-7xgj-8392-5q4r, GHSA-vqqp-x5qm-5qp4), and reject oversized signed tokens before allocating their segments by updating joserfc to 1.7.6 (GHSA-9pg5-8c7x-5hfx; 6bae6cd).

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.4; older dependencies retain the security advisories.

[0.15.5]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.5

## [0.15.4] - 2026-10-31

_No changes to the published package._

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.3 and 0.15.2; keep current controls and credentials.

## [0.15.3] - 2026-10-31

### Changed

- Reuse the provider-neutral `account-connections` library for explicit account choices, grant checks and native selection controls (#1).

### Fixed

- Reject malformed shared-selection grants with a controlled response while preserving valid retained and migrated grant revisions (#1).

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.2; keep the current controls and credentials.

## [0.15.2] - 2026-10-31

_No runtime changes from 0.15.1; keep release notes self-contained for public distribution._

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.0 and 0.15.1.

## 0.15.1 - 2026-10-31

_No runtime changes from 0.15.0; add maintained release notes for publication. Earlier releases were not recorded here; see their tags._

### Upgrade

- Action required: none.
- Rollback: compatible with 0.15.0.

## [0.15.0] - 2026-10-31

### Changed

- **Breaking:** Require `account_context` from the latest `hktv_get_cart` when calling `hktv_update_cart` in people mode; reject stale account choices before changing a basket ([public changes](https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2)).
- **Breaking:** Migrate hosted people controls to version 2 while retaining ownership, shares, disconnected choices and accounting; use compatible readers and browser writers together ([public changes](https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2)).
- Make owned and shared account selection explicit on My connections and let owners choose whether a share includes order history ([public changes](https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2)).

### Fixed

- Preserve healthy account controls during partial sharing failures and keep sign-in recovery on the configured login route ([public changes](https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2)).
- Use clearer connection status, recovery and sign-in instructions while preserving unsent choices and keyboard focus ([public changes](https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2)).

### Upgrade

- Action required: stop hosted traffic and all people-mode state users before replacing readers and browser writers together; refresh MCP tool catalogues and read the current basket before updates. See [hosted-control upgrades](docs/PERMISSIONS.md#upgrading-hosted-controls).
- Rollback: incompatible with 0.14.x after version-2 controls are written; recover forward with version-2-aware code while preserving current sessions, grants and revocations.

[0.15.2]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.2
[0.15.0]: https://github.com/benjamin-di/hktvmall-mcp-server/compare/v0.14.6...v0.15.2

[0.15.3]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.3

[0.15.4]: https://github.com/benjamin-di/hktvmall-mcp-server/releases/tag/v0.15.4