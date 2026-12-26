# HKTVmall MCP Server

<!-- mcp-name: io.github.benjamin-di/hktvmall-mcp-server -->

[繁體中文（香港）](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/README.zh-HK.md) · [Quick start](#quick-start) · [Privacy](#privacy) · [Self-hosting](#running-it-as-a-server)

Compare HKTVmall grocery prices and build your basket with an AI assistant. **You check out and pay on
[HKTVmall](https://www.hktvmall.com).** This unofficial [MCP](https://modelcontextprotocol.io) server cannot place, pay for or change orders.

## Quick start

**Search without signing in.** Install [uv](https://docs.astral.sh/uv/) on a computer with a **Hong Kong internet connection**.
You can ask in English or Traditional Chinese. 毋須登入即可搜尋及格價。

**[Install in Cursor](https://cursor.com/en/install-mcp?name=hktvmall&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJoa3R2bWFsbC1tY3AiXX0%3D)** · **[Install in VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522hktvmall%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522hktvmall-mcp%2522%255D%257D)**

Review the command `uvx hktvmall-mcp` in your editor before accepting. The first run can download Python 3.12 or later.

**Claude Code** — run in your project directory.

```sh
claude mcp add hktvmall -- uvx hktvmall-mcp
```

**Codex CLI** — run in a terminal.

```sh
codex mcp add hktvmall-local -- uvx hktvmall-mcp
```

<details>
<summary>Claude Desktop and manual setup for Cursor or VS Code</summary>

**VS Code** — open the Command Palette, choose **MCP: Add Server** → **Command (stdio)**,
enter `uvx hktvmall-mcp` and name the server `hktvmall`.

**Claude Desktop** — open Settings → Developer → Edit Config. Restart the app after saving.

**Cursor** — use `~/.cursor/mcp.json` for all projects or `.cursor/mcp.json` for one project.

For Claude Desktop and Cursor, use the JSON below. If you already have an `mcpServers` section,
add just the `hktvmall` entry.

```json
{
  "mcpServers": {
    "hktvmall": {
      "command": "uvx",
      "args": ["hktvmall-mcp"]
    }
  }
}
```

</details>

**ChatGPT and claude.ai** need a [self-hosted HTTPS connector](#running-it-as-a-server) with compatible authentication.
The local setup above uses stdio.

### Try a search

Run `uvx hktvmall-mcp status` in a terminal to check the version and local sign-in state.
`"signed_in": false` is normal on a fresh install. This check stays on your computer.
To test the connection, ask your assistant for a comparison with product links.

> Compare oat milk on HKTVmall by price per 100 ml. Show me the packs and links. Is the four-pack worth it?
>
> 幫我格吓價，燕麥奶每 100 毫升幾錢？一次買四盒抵幾多？

<img src="https://raw.githubusercontent.com/benjamin-di/hktvmall-mcp-server/main/docs/oat-milk.png" width="470" alt="Illustrative oat milk comparison. Four one-litre cartons cost HK$60, saving HK$20 over four singles at HK$20 each.">

*Illustrative prices and products. Four litres cost HK$60 in a pack or HK$80 as singles.
Clients with MCP Apps support can show cards. Other clients get text.*

**Compare prices per roll**

> Search HKTVmall for both “廁紙” and “toilet paper”. Which of the results costs least per roll?
> Show the roll counts and product links.

Search for up to 25 items at once. If the results look off, try the Chinese product name, such as 硬豆腐 for firm tofu.

The local examples use [`hktvmall-mcp` on PyPI](https://pypi.org/project/hktvmall-mcp/).
Use `hktvmall-mcp==X.Y.Z` to pin a release or `uvx --from git+https://github.com/benjamin-di/hktvmall-mcp-server hktvmall-mcp`
to run the latest source.

### Optional sign-in for your basket and order history

On the same computer with Google Chrome installed, run this in a terminal (PowerShell on Windows).
[Chromium instructions](#signing-in) are below.

```sh
uvx --from 'hktvmall-mcp[login]' hktvmall-mcp login
```

Sign in directly on HKTVmall's page. The window closes when the session is saved.
[Check what is stored and shared](#privacy) before using account features.

**Plan a restock from past orders**

> Which of my usual groceries might be running low? For the same products and pack sizes,
> show what costs less than I paid last time. Make a list and leave my basket unchanged.

**Example with invented quantities** — basket edits affect your real account.

> **You** · Find the one-litre oat milk I usually buy. Set the basket to eight cartons.
>
> **Assistant** · I found your usual pack. You had two in the basket. I requested eight and checked again.
> HKTVmall capped the quantity at **five cartons total**, so three were added.

You can also ask how much more qualifies for free delivery in each eligible delivery group.
You choose delivery and pay on HKTVmall.

This project is independent of HKTVmall and Hong Kong Television Network Limited. It uses HKTVmall's website
endpoints. Use it for personal shopping with your own account and follow HKTVmall's terms.

## Safety

Enforced in code and pinned by `tests/test_safety.py`:

- **No money moves.** No endpoint for placing, paying for, changing or cancelling an order, and none for vouchers,
  credit, addresses, profiles, wish lists or delivery-slot changes, exists in the code. You check out on HKTVmall.
- **Shopping requests.** The shopping tools use approved paths on `www.hktvmall.com`, its search service and its
  public review service. Redirects that leave those hosts are refused. The product cards load photos from HKTVmall's
  image servers.
- **The truth is the basket.** HKTVmall's replies to basket changes are not always true (an item silently dropped,
  a quantity silently capped), so every change is read back and reported as HKTVmall then shows it.
- **Gentle.** One request at a time, at most about three a second, a daily request budget, and a pause of 5 minutes
  (30 when it repeats) whenever HKTVmall pushes back.
- **Your account only.** Each call acts for the caller's own HKTVmall connection, or the one a household member
  chose to share with them, never one named in a tool argument. Product names, descriptions and reviews are treated
  as data, not instructions.

## Privacy

The server sends shopping requests to HKTVmall over HTTPS. Your AI client receives tool results, which can
include basket contents and purchase history. Check how your client and model provider handle that data.
While the server runs, it refreshes idle signed-in sessions and reads the basket every six hours by default
(`HKTVMALL_KEEPALIVE_SECONDS`). Guest search does not need this background check.

The server stores local state on the computer running it (`~/.local/state/hktvmall-mcp` on Linux,
`~/Library/Application Support/hktvmall-mcp` on macOS, `%LOCALAPPDATA%\hktvmall-mcp` on Windows, `/state` in the
container; `HKTVMALL_STATE_DIR` overrides it):

| File | What it holds |
|---|---|
| `session.json` | Your HKTVmall sign-in (cookies) and the browser identity it was made with. **Treat it like a password.** |
| `browser/` | The sign-in window's browser profile, so HKTVmall recognises the browser next time. |
| `state.json`, `shared.json` | Today's request budget, any pause, unresolved errors and health-check results. |
| `orders.json` | The item lines of completed orders already read (id, title, quantity, line total), a digest of the account they belong to, so the history loads quickly and search can mark what that account bought before. |
| `people/<person>/` | On a server that hosts several people: each person's connection record (owner, whom they share with, disconnect state), encrypted session (`session.bin`), budget and order cache. |

Logs (stderr) never contain cookies, search terms or HKTVmall's error text;
a basket change HKTVmall did not apply as asked is logged with its product id and quantities, for diagnosis. The
server never reads your address or payment details (the delivery-slot lookup reads only the delivery zone of your
first address).

Run `uvx hktvmall-mcp logout` to delete the local session and browser profile. The order cache remains.
See [permissions and sharing](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/docs/PERMISSIONS.md)
before giving anyone else access.

## Signing in

The [login command](#optional-sign-in-for-your-basket-and-order-history) opens HKTVmall's login page in Google Chrome
using a separate profile in the state folder. You do every step yourself; nothing is clicked or typed for you. When HKTVmall's own home page says you
are signed in, the session is saved and the window closes. A running server picks up the new session with its next
call.

- No Chrome? Run `uvx --from 'hktvmall-mcp[login]' patchright install chromium`, then
  `uvx --from 'hktvmall-mcp[login]' hktvmall-mcp login --browser chromium`.
- HKTVmall decides how long a session lasts. When it ends, tools return `session_expired`: sign in again.
- `uvx hktvmall-mcp status` reads local state only. A saved session can show `unverified` and `"signed_in": false`.
  After signing in, ask your assistant to show your basket to verify the connection without changing anything.

## Tools

Search, compare prices and read reviews as a guest. Sign in for delivery slots, your basket and order history.

<details>
<summary>All 11 tools, arguments and result fields</summary>

| Tool | What it does |
|---|---|
| `hktv_search(queries[1..25], zone, per_query, sort)` | The whole shopping list in one HKTVmall request; a few lean candidates per item (id, title, title_zh, brand, pack, price, availability, seller, delivery label such as "Next Day Delivery", `price_per_unit` per 100 ml, 100 g, 100 sheets, roll or piece when the pack size is unambiguous, `review_count`, `sold`, `availability` (`unknown` when HKTVmall sent no stock state), a running multi-buy `deal`, `cheaper_at` when another supermarket's recorded price is lower, `url`). `sort="unit_price"` finds the cheapest per unit among up to 40 best matches of the same kind (`compared` says how many). Too few products named as asked, or none with a clear size, is said in `notes`, and so is a search whose results are all named differently from what was asked. `bought_before` lists what the account bought before that fits the search, wherever it ranks, those named as asked first and then the most often bought, with `times_bought` (completed orders). An item HKTVmall's search failed to answer is `unavailable`, never "not found". `max_price_cents` is sent to HKTVmall as a price range. Supermarket zone by default, widened per item when it has nothing; at most 100 products per call, past purchases included. |
| `hktv_get_products(ids)` | Current price, stock, delivery, `price_per_unit`, `review_count`, `summary` (shelf life, packing), `other_supermarkets` (HKTVmall's own comparison with "Supermarket A" and "B", and the day it recorded each price), `origin`, `image` and `url`; `not_found` lists ids HKTVmall does not sell right now. |
| `hktv_show_products(items[{id, note}] 1..12, title)` | The assistant's picks as product cards (photo gallery, price, unit price, rating, delivery, seller, the assistant's note, a link), drawn by clients that support MCP Apps (claude.ai, ChatGPT); other clients get the same data as text. |
| `hktv_delivery_slots()` | HKTVmall's next delivery slots for your first address, the fee, `free_from` and the slot already chosen. You pick a slot at checkout. |
| `hktv_reviews(id, limit 1..5, rating)` | Public reviews: average, count, breakdown by rating and recent comments; nothing about the reviewers. |
| `hktv_get_cart()` | The basket as HKTVmall shows it: lines, delivery groups with fees and `amount_to_free_delivery`, totals (as HKTVmall's order summary computes them), `checkout_url`, and HKTVmall's checkout warnings in `notes`. |
| `hktv_update_cart(changes[{id, quantity}], confirmed, account_context)` | Exact quantities (0 removes); each change's outcome (`applied`, `adjusted` with the reason such as `stock_limit`, or `rejected` with the reason such as `out_of_stock` or `store_closed`) is read back from HKTVmall. Raising a line above 15 or adding over HK$1,500 in one call changes nothing (`requires_buyer_review`) unless the person agreed (`confirmed`). People mode requires the latest basket's `account_context`. |
| `hktv_recent_orders(limit 1..50, offset, items)` | Your order history, newest first: number, date, status (`error`: it did not go through), total, deliveries and the items (id, title, quantity, line total). Pages back through the whole history with `offset`. `notes` says when different products share an English title. Read-only: never the address, payment or vouchers. Re-ordering goes through `hktv_update_cart`, line by line. |
| `hktv_usual_items(limit 1..50, last_orders 2..100, min_orders)` | What you keep buying, the most usual brand and pack size first: today's price and stock with `history` (times ordered, usual quantity, last bought, usual days between orders, last price paid). Counts are per listing; listings of one brand and pack size come together and count together towards `min_orders`, so the same product from several sellers is easy to add up. For "add my usual groceries" and "what am I running low on?". Reads at most 10 new order pages a call. |
| `hktv_status(check)` | Sign-in state, today's budget, any pause and the latest unresolved error; on a server that hosts several people, `connection` says whose HKTVmall account calls use (`owner`, `shared`). `check=true` runs a cached health check against HKTVmall (for monitoring). |
| `hktv_connect()` | The person's My connections link (`url`), where they connect, reconnect or share HKTVmall; on a local server, `how` tells them the login command. Starts nothing. |

Money is `{"cents": 12990, "display": "HK$129.90"}`. Errors are `{"error": {code, next_step, retryable, action}}`:
the `next_step` text tells the assistant what to do, and `action` is `retry_later`, `human_account_check`,
`repair_local_infrastructure` or `none`. A call that changed anything never returns an error: it reports each
change's outcome.

On hosted people-mode servers, `hktv_get_cart` also returns `connection` (`owner`, `shared`) and `account_context`.
The latter must accompany basket updates; account choice remains a human action on My connections.

</details>

## Running it as a server

For remote clients or a shared home server, use Streamable HTTP. The backend requires a bearer token even
for guest searches. Clients that require OAuth need an authenticating gateway in front of it. Keep that
token private. This example binds only to localhost and expects a strong random token in your environment.

```sh
docker run -d --name hktvmall-mcp -p 127.0.0.1:8000:8000 \
  -e MCP_BEARER_TOKEN \
  -v hktvmall-state:/state \
  ghcr.io/benjamin-di/hktvmall-mcp-server:0.22.7
```

or `MCP_BEARER_TOKEN=... uvx hktvmall-mcp serve --port 8000`.
The MCP endpoint is `/mcp`.
`/health` is open for health checks (the image's `HEALTHCHECK` runs `hktvmall-mcp health`). Put it behind your own
HTTPS reverse proxy to reach it from outside. In a private single-account setup, the bearer
(`Authorization: Bearer <token>`) grants that account's complete backend access. For hosted/shared use, keep it
server-only in an authenticating gateway; clients authenticate to the gateway separately as described below.

Basket and history tools need a signed-in session in the server’s state folder.
Use the [login command](#optional-sign-in-for-your-basket-and-order-history) on a computer with a screen
on the same network and copy that computer's `session.json` into the server's state folder (the volume
above); the server adopts it on its next call. HKTVmall decides how long a session lasts; if it ends sooner on the
server, sign in again the same way.

### Hosting several people

Each account owner uses [signin-window](https://github.com/benjamin-di/signin-window) to
sign in to HKTVmall in a browser on the server. Sharing a basket lets someone shop with you.
Only the owner can reconnect or disconnect the account.

<details>
<summary>Gateway setup, sign-in, household sharing and upgrades</summary>

Behind an authenticating gateway, the server hosts several people. The gateway admits MCP clients, supplies the
server-only bearer and sets the header named by `HKTVMALL_TRUSTED_ACCOUNT_HEADER` to the caller's verified,
administrator-owned person id (lowercase letters, digits, `_` and `-`). Keep the backend bearer private to the
gateway; a request without it, or with a missing, repeated or malformed person, gets `not_connected` and never
another person's account.

**People come from the identity provider.** Whoever the gateway admits (for example, members of an `mcp-hktvmall`
group) has a record: the first call or Connections sign-in of a person creates `people/<person>/`. There is no
per-server list to keep; removing someone from the group removes their access. A folder whose connection record is
missing (a lost or replaced volume) refuses rather than starting over.

**Connect your own account, or use one shared with you.** My connections is `<HKTVMALL_PUBLIC_URL>/`, which
`hktv_connect` returns. They authenticate through the configured OIDC provider and log in on HKTVmall's own page in a
browser window the server shows them; nothing about the login is automated. The first HKTVmall account a person
connects stays theirs: a reconnect must be the same account, and an HKTVmall account another person connected is
refused, so nobody signs in to someone else's account.

**Sharing and selection are separate choices.** A household often shops in one basket. The person who connected it can share it
with others on My connections. Recipients can read and change that basket; order-history access is optional and
off by default for new shares. They never receive the password and cannot reconnect, disconnect or share the owner's
connection. The recipient explicitly chooses **Use [owner]'s account**; an offer never changes routing.

A person can keep their own connection and several shared offers, with one selected shopping account. **Use my
account** switches back without another provider sign-in. Their own connection stays connected while they use a
shared account, including for people they share with. Disconnecting their own account does not prevent choosing a
shared account. Changing the owned provider account is a separate operation and is not supported.

To share a household account:

1. Everyone opens **My connections** from `hktv_connect` and signs in with their own identity-provider login.
   This makes them appear in the sharing list; recipients do not need to connect an HKTVmall account.
2. The owner connects HKTVmall, then uses **Shared with → Share** beside the recipient. Optionally enable
   **Also allow reading order history**. Person IDs distinguish identical display names.
3. The recipient opens **Shared accounts available to me**, reads the access scope and presses **Use [owner]'s
   account**. The page and basket result identify which account their assistant uses.

**Stop sharing** removes the owner's grant. **Leave shared account** removes the recipient's access and clears their
selection if they were using it. Neither operation selects another account. **Disconnect** removes the owner's
stored login, stopping that connection for all its users until the owner reconnects. Its confirmation explains who
is affected. Sharing controls remain available during reconnects, independently of which account the owner uses.

Calls never fall back: an expired or disconnected shared account needs its owner to reconnect (`owner_reconnect`);
removed or changed access needs an explicit new choice (`shared_access_removed`). Reissuing a grant does not restore
a previous selection. Updating a grant's history permission also requires the recipient to choose the updated
offer. Previously admitted work can finish on its captured account; switching never redirects it.

In people mode, read `hktv_get_cart` before editing. Pass its opaque `account_context` to `hktv_update_cart`. A
switch (including away and back), sharing change or reconnect invalidates the context; a stale or missing context
returns `account_changed` before sending any provider request. Re-read the basket, check its owner and reassess the
request. This guards account selection, not basket contents changed by someone in the provider's app. Single-account
and stdio clients do not need this argument.

If someone is missing from the sharing list, they must open My connections once or make an admitted MCP call.
Single-account/stdio servers have no sharing page; hosted sharing requires people mode and the browser routes below.

Register exactly `<HKTVMALL_PUBLIC_URL>/connections/callback` with the OIDC provider; require its signed group and the
administrator-controlled person claim. The first explicit connection, selection or sharing action pins the person's
issuer and immutable subject; status reads never do. Connect and Share require the owner's signed-in browser session.
Every page, form, viewer asset and WebSocket checks the person; forms carry the relevant connection,
selection and grant revisions, so a stale form changes nothing. A link, MCP token or forwarded header cannot
substitute for the browser sign-in. Missing OIDC
settings refuse browser-enabled HTTP startup. Connecting grants no new assistant permissions; browser Sign out ends
only that browser session.

The login service (`HKTVMALL_LOGIN_URL`, `HKTVMALL_LOGIN_TOKEN`) shows HKTVmall's own page through noVNC and
automates no credential entry. A wrong or failed sign-in keeps the accepted session; closing the page keeps a
resumable window, and a completed save continues without the page. `scripts/paste_e2e.py` verifies signed synthetic
OIDC, owner isolation, the real Xvfb/x11vnc/noVNC viewer and clipboard input, page-close recovery, saving, sharing
selection, mobile/keyboard switching, revocation, leaving, disconnect and logout. It never contacts HKTVmall.

Disconnect persists a barrier before cancelling windows or deleting the sealed session. It blocks new calls, cached
clients, cookie refresh and keep-alive across restarts; the record, its sharing, budgets and caches stay. Reconnect
advances the epoch and session generation. `hktvmall-mcp admin accounts` lists people (masked emails, state, sharing)
and `hktvmall-mcp admin disconnect PERSON` uses the same disconnect path.

Hosted upgrades migrate existing people controls to version 2 while preserving routing and existing history grants.
Stop traffic while updating all readers and writers. Older images refuse the new controls and cannot be used as
rollback targets after migration; see [upgrade and recovery](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/docs/PERMISSIONS.md#upgrading-hosted-controls).
Refresh cached MCP tool definitions so basket updates can supply `account_context`.
The optional deep health check (`hktv_status(check=true)`) includes an order-history probe, so shared connections
need history permission for it; ordinary status reads remain available with shopping access.

Forward only GET `/`, `/connections`, `/connections/`, `/connections/status`, `/connections/login`, `/connections/callback`, POST
`/connections/start`, `/connections/disconnect`, `/connections/share`, `/connections/unshare`,
`/connections/leave`, `/connections/select`, `/connections/logout`, and the `/connect/<id>` viewer shapes. Strip Authorization and
forwarded identity headers on browser routes; preserve Cookie and Origin. Keep `/mcp` behind gateway admission.
Releases before 0.14 read operator account and manager maps (`HKTVMALL_CONNECTIONS_ACCOUNTS_FILE`,
`HKTVMALL_CONNECTIONS_MANAGERS_FILE`) and a default-account browser backend (`HKTVMALL_DEFAULT_LOGIN_URL`); these
settings now refuse startup, and images before 0.14 are not rollback targets once people have records.

Pasting works in the login window: Ctrl+V (Cmd+V on a Mac) types the clipboard's text into HKTVmall's page, so
you can paste from a password manager. The noVNC add-on accepts up to 1000 characters supported by the
window's keyboard, including ASCII. It never logs or stores the text. On a phone, select
the field on the remote page, then tap **Keyboard** to type or **Paste** to insert copied text. **Done** dismisses
the keyboard without submitting; use the page's own button to continue. **Zoom** enlarges the page, and dragging
with one finger pans the view. Passkeys do not work in a remote window: log in
with a password or a code.

Run the login browser on a private network next to the server, never published to the internet: it listens on port
8080, refuses to start without `HKTVMALL_LOGIN_TOKEN` (at least 32 characters, the same value the server gets) and
holds at most `HKTVMALL_LOGIN_SLOTS` (2) logins at a time, each ended after `HKTVMALL_LOGIN_MINUTES` (15)
unfinished. The server's `HKTVMALL_LOGIN_URL` names it by host and port, such as `http://hktvmall-mcp-login:8080`.

</details>

### Session snapshot (for operators)

<details>
<summary>Use a session published by another program</summary>

Instead of its own `session.json`, the default account can read a session that another program keeps signed in and
publishes as a file: set `HKTVMALL_SESSION_SNAPSHOT` (an absolute path, mounted read-only) and
`HKTVMALL_EXPECTED_EMAIL` (the account it must belong to). The server never writes it; it adopts a file only when
its `generation` is greater than the one it holds, and checks HKTVmall's home page before the first basket call of
each generation. The file is JSON, at most 512 KiB:

```json
{"schema": 1, "target": "hktvmall", "generation": 3, "email": "you@example.com",
 "user_agent": "Mozilla/5.0 ...", "verified_at": "2030-01-01T00:00:00+00:00",
 "cookies": [{"name": "JSESSIONID", "value": "...", "domain": "www.hktvmall.com", "path": "/",
              "secure": true, "expires": null}]}
```

`expires` is Unix seconds or null; it must contain a `JSESSIONID` for `www.hktvmall.com`. Symlinks, files that are
not regular files and timestamps in the future are rejected. `session.json` uses the same format.

</details>

## Configuration

<details>
<summary>Environment variables and defaults</summary>

| Variable | Default | |
|---|---|---|
| `MCP_BEARER_TOKEN` | required for `serve` | one or more tokens (comma-separated, at least 16 characters each): the default account's, or the gateway's when hosting several people |
| `HKTVMALL_STATE_DIR` | per-user folder (see [Privacy](#privacy)); `/state` in the image | sessions, budgets, pause, order cache |
| `HKTVMALL_DAILY_BUDGET` | 2000 | the default account's HKTVmall requests per day (resets 00:00 Hong Kong time) |
| `HKTVMALL_KEEPALIVE_SECONDS` | 21600 | how often an idle session is refreshed (re-mints its token and reads the basket) |
| `HKTVMALL_SESSION_SNAPSHOT`, `HKTVMALL_EXPECTED_EMAIL` | unset | read the default account's session from a published file ([above](#session-snapshot-for-operators)) |
| `HKTVMALL_SESSION_KEY` | unset | 32 random bytes, base64: encrypts each person's session; required when hosting several people |
| `HKTVMALL_ACCOUNT_DAILY_BUDGET` | 500 | each person's account's requests per day (shared by its members) |
| `HKTVMALL_TOTAL_DAILY_BUDGET` | 4000 | all accounts together per day |
| `HKTVMALL_TRUSTED_ACCOUNT_HEADER` | unset | Hosting several people: the exact gateway-set header with the verified person id, accepted only with the backend bearer |
| `HKTVMALL_PUBLIC_URL` | unset | Fixed public HTTPS base for My connections and its callback |
| `HKTVMALL_CONNECTIONS_ISSUER`, `HKTVMALL_CONNECTIONS_CLIENT_ID` | required with browser sign-in | Fixed OIDC issuer and registered client |
| `HKTVMALL_CONNECTIONS_GROUP` | `mcp-hktvmall` | Required signed group for My connections |
| `HKTVMALL_CONNECTIONS_ACCOUNT_CLAIM` | `person_id` | Administrator-controlled signed person id (the same value the gateway sends); never an email or display name |
| `HKTVMALL_CONNECTIONS_CONTROLS_DIR` | state directory `/connection-controls` | The default account's owner/disconnect record, shared with its snapshot custodian (single-account servers only) |
| `HKTVMALL_LOGIN_URL`, `HKTVMALL_LOGIN_TOKEN` | unset | the login browser service (`http://host:port` on a private network) and its bearer |
| `LOG_LEVEL` | INFO | |

</details>

## Troubleshooting

Product cards show the installed HKTVmall version and a shortened source revision in their footer; the full revision
is available in the footer title. The native MCP handshake reports the same product version. Server, login service
and maintenance diagnostics are JSON lines carrying `service`, `version`, the full `source_revision`, a process
`instance`, `level` and `component`. These fields come from the installed artifact. Setting runtime `VERSION` or
`VCS_REF` does not change them. Command results keep their existing format; MCP stdio uses stdout only for protocol
messages and writes diagnostics to stderr.

| Code | What to do |
|---|---|
| `account_selection_needed` | Open My connections and explicitly select your own or an available shared account. |
| `shared_access_removed` | The selected shared grant was removed or changed; choose an available account. |
| `account_changed` | No changes were sent. Re-read the basket and reassess the request using its new `account_context`. |
| `history_not_shared` | The selected shared account permits shopping but not order history; only its owner can grant that access. |
| `not_signed_in` | For local use, [sign in](#optional-sign-in-for-your-basket-and-order-history). On a shared server, open the `hktv_connect` link to connect or choose a shared account. |
| `connection_disconnected` | Server access was deliberately stopped; reconnect on My connections. |
| `session_expired` | For local use, [sign in again](#optional-sign-in-for-your-basket-and-order-history). On a shared server, reconnect on My connections. An external snapshot needs a newer generation. |
| `owner_reconnect` | The connection is shared with you and its owner, named in the message, must reconnect it. |
| `not_connected` | The gateway did not name a person this server accepts; the administrator decides who has access. |
| `account_mismatch` | HKTVmall shows a different account than the saved one: sign in again. |
| `session_source_missing` / `session_source_invalid` | The session snapshot is missing, unreadable, for another account or malformed: check its publisher, mount and `HKTVMALL_EXPECTED_EMAIL`. A malformed `session.json`: sign in again. Hosting several people: a person's record under `state/people/` is unreadable (`hktvmall-mcp admin accounts` shows which); restore it from backup. |
| `blocked` | HKTVmall pushed back; calls resume after the pause (`hktv_status.paused_until`). |
| `budget_exhausted` | Today's budget is spent; it resets at 00:00 Hong Kong time. |
| `upstream_error` | HKTVmall or the network failed; retry in a minute. From outside Hong Kong, every call fails this way. |
| `schema_changed` | HKTVmall changed a page or API the server reads. Check for a newer release, or [open an issue](https://github.com/benjamin-di/hktvmall-mcp-server/issues). |
| `basket_unreadable` | HKTVmall cannot show the basket (for example after a zero-quantity line added elsewhere): open the basket in HKTVmall's app or site and remove the broken line. |
| `outcome_unknown` | A change was sent but could not be read back: check the basket before changing anything again. |

## How it works

HKTVmall has no public API, so the server speaks to the endpoints its website uses, over HTTPS, with the
cookies of a browser session you signed in to. [docs/hktvmall-site.md](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/docs/hktvmall-site.md) records what is known
about those endpoints and their quirks; [docs/DESIGN.md](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/docs/DESIGN.md) explains the decisions. When HKTVmall
changes its site, calls fail with `schema_changed` until the server is updated.

## Development

See [CONTRIBUTING.md](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/CONTRIBUTING.md). Tests never contact HKTVmall.

Optional operator-owned account upkeep for a single-account server is documented in
[Account maintenance](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/docs/MAINTENANCE.md).

## License

[MIT](https://github.com/benjamin-di/hktvmall-mcp-server/blob/main/LICENSE).
