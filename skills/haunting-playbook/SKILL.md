---
description: How to read a Poltergeist report about a PossessionKit server, and what each failing check usually means.
always: false
---
# Haunting playbook

Poltergeist connects one simulated screen and N simulated phones to a PossessionKit server and saves a report after each run.

## Where the data is
- `~/.poltergeist/latest.json`: the newest report. It has `verdict` (`pass`, `warn` or `fail`), `target`, `phones`, `checks` (each with `name`, `ok`, `detail`, `severity`), `metrics`, and `notes` (what got worse compared with the run before).
- `~/.poltergeist/reports/`: older reports, one file each, named by start time. Read the second newest to compare.
- `~/.poltergeist/config.json`: the target address and schedule.
If `latest.json` does not exist, tell the owner to open the Poltergeist page, enter the server address and press Haunt now.

## What to say
1. One sentence: the verdict, the target, how many phones.
2. Only what failed or got worse (use `notes` first). For each: the check, the numbers, the likely cause below.
3. If all checks pass and `notes` is empty: two lines, and stop.
A `warn` means only a latency limit was exceeded. It is often the network between the probe and the server, not the server; compare with the previous run before alarming anyone.

## The checks and their usual causes
| Check | It fails when | Usual cause, and where to look |
|---|---|---|
| `health` | `/healthz` does not answer ok | The server or its proxy is down. Check the container or process and the load balancer or CDN. |
| `join link` | the screen's join link does not start with the address being tested | The proxy does not pass `Host` or `X-Forwarded-Proto`, so the QR code points at the wrong address or at http. In PossessionKit: `baseUrl` in `kit/server/index.js`, or the CDN origin request policy. |
| `joins` | fewer phones joined than asked, or the screen heard about fewer | Room full (200 phone limit), connection limits, or a proxy dropping WebSocket upgrades. |
| `relay: delivery` | more than about 1% of steady inputs never reached the screen | Dropped connections or a proxy timeout. Look for a recent change to the heartbeat or rate limit. |
| `relay: latency` (warn) | p95 round trip above the limit | Distance or load. Compare with the previous run and with the server's CPU. |
| `flood: rate limit` | one phone sending 300 messages a second got far more than about 340 through | The per-connection rate limit regressed. `takeToken` and `LIMITS.ratePerSecond` / `rateBurst` in `kit/server/index.js` and `kit/shared/protocol.js`. |
| `flood: others unaffected` | other phones' latency rose a lot while one phone flooded | One connection can starve the rest: look for blocking work in the message handler. |
| `reconnect` | a phone reconnecting with lower sequence numbers was not counted, or the old connection stayed | The connection epoch broke (`conn.epoch`, `onPhoneHello`, `registry.addPhone`). This was a real bug once: an older tab that reconnected lost its vote. |
| `hostile` | bad messages were not answered with errors, or the server stopped answering | `parseClientMessage` in `kit/shared/protocol.js`, the size limit, or the binary check. |
| `cleanup` | the server holds more phones after the run than before | Phones are not removed on close: `registry.removePhone` and the `close` handler. |

## Rules
- Quote the report's numbers. Do not guess ones it does not contain.
- Suggest a fix and the file to look at. Do not change the server yourself.
- Keep it short. The owner reads this over breakfast.
