# Using the API from outside tools

Any member can make an **API key** under *Members* (or *Administration*) → *API keys*. A key lets a
spreadsheet, a stats page or a script call the Marches API as that member, in that one campaign.

- A key sees exactly what its member sees: fogged hexes, DM notes and hidden character sections
  stay hidden from a player's key, just as in the app.
- A key only reads (`GET`), unless a DM ticks **Can award XP and currency**. That key may also
  `POST` rewards, and nothing else:
  - `POST /api/adventures/{id}/rewards`: rewards for a finished session
  - `POST /api/characters/{id}/ledger`: one ledger entry (XP, gold, any campaign currency)
  - `POST /api/ledger/{id}/correct`: correct an entry
- It can't sign in, read its member's alerts, list their other campaigns or manage keys.
- It stops working when revoked, when it expires, or when its member leaves the campaign. If a DM
  loses the DM role, their reward key can only read.
- Marches keeps only a SHA-256 hash of each key. The key is shown once, when it is made.

## Calling it

```sh
curl -H "Authorization: Bearer mk_…" https://marches.example.com/api/campaigns/<campaign id>/characters
```

Useful reads:

| What | Endpoint |
| --- | --- |
| The campaign and its settings | `GET /api/campaigns/{id}` |
| Characters, levels and XP | `GET /api/campaigns/{id}/characters` |
| Balances of every character | `GET /api/campaigns/{id}/balances` |
| Adventures (`when=upcoming\|past\|all`) | `GET /api/campaigns/{id}/adventures` |
| Statistics | `GET /api/campaigns/{id}/stats` |
| Wiki pages / one page | `GET /api/campaigns/{id}/wiki`, `GET /api/wiki/{page id}` |
| Chronicle | `GET /api/campaigns/{id}/journal` |
| Catch-up digest | `GET /api/campaigns/{id}/catchup?since=2026-01-01T00:00:00Z` |

Award 300 XP to a character:

```sh
curl -X POST -H "Authorization: Bearer mk_…" -H "Content-Type: application/json" \
  -d '{"currency": "xp", "amount": 300, "reason": "Downtime training"}' \
  https://marches.example.com/api/characters/<character id>/ledger
```

The full, typed list of endpoints is the OpenAPI document at `/api/docs`, which the server shows
when `API_DOCS=true` is set in `.env`.

## Calendar feeds

`GET /api/me/calendar` (signed in, not with an API key) returns the member's private iCal addresses:
`url` (adventures they're signed up for or running, in every campaign) and `campaign_urls` (every
adventure they can see, per campaign). The addresses need no sign-in, so `POST /api/me/calendar/reset`
replaces them. Drafts are never included; cancelled adventures stay with `STATUS:CANCELLED` so
calendars remove them.
