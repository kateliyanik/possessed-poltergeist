# Poltergeist

**A Kiro Crew app that haunts a [PossessionKit](https://github.com/kateliyanik/possessed) server every night.**
It connects one simulated screen and dozens of simulated phones, makes them join, steer, flood, reconnect and misbehave, and a Crew agent tells you each morning whether anything got worse.

Built for Kiroween 2026 with Kiro. Created during the Submission Period.

![The Poltergeist page in the Kiro Crew dashboard: verdict, relay latency, input lost, the server address with Save and Haunt now, the ten checks of the latest run and the recent nights](docs/crew-dashboard.png)

*The Poltergeist page in Kiro Crew, after a haunting of a deployed PossessionKit server: all ten checks passed with 20 simulated phones.*

## Why it exists
PossessionKit's promise is fairness: one phone, one vote, and no phone can drown the room. Those promises break quietly: a proxy change drops WebSocket upgrades, a refactor loosens a rate limit, a deploy makes the join link say `http`. Nobody notices until a room of real people is standing there. Poltergeist checks the promises every night, against the real deployed server, the way a crowd would.

## What it checks
| Check | What it does |
|---|---|
| `health` | `/healthz` answers ok |
| `join link` | the screen's join link uses the address under test (https stays https) |
| `joins` | every phone joins and the screen hears about each one |
| `relay: delivery` / `relay: latency` | phone input reaches the screen; loss and p50/p95/p99 latency are measured by timing each input end to end |
| `flood: rate limit` | one phone sending 300 messages a second is rate limited |
| `flood: others unaffected` | the other phones keep their latency while that happens |
| `reconnect` | a phone that reconnects with lower sequence numbers (a rescanned page) still counts, and the old connection is replaced |
| `hostile` | malformed, unknown, binary and oversized messages get errors, not a crash |
| `cleanup` | afterwards the server is healthy and holds no stray phones |

The verdict is `pass`, `warn` (only a latency limit was exceeded) or `fail`. Each report also lists **what got worse** compared with the previous night.

## How it uses Kiro Crew
| App Kit part | Here |
|---|---|
| **Backend process** (`backend/server.py`) | Runs hauntings on demand and once a day (from 02:00, or the first time the app is up after that if the computer was off), stores reports as plain JSON files, serves the dashboard. Standard library only. |
| **Dashboard page** (`ui/`) | Verdict, relay latency, loss, every check with its numbers, and the last 14 nights. Enter an address and press **Haunt now**. |
| **Agent** (`agents/poltergeist.json`) | Reads the newest and the previous report and explains what changed, in plain language. It suggests fixes; it never changes the server. |
| **Skill** (`skills/haunting-playbook/`) | What each check means and the files in PossessionKit where each failure usually comes from. |
| **Cron** (`morning-summary`) | Every morning at 10:30 a script cron (`backend/morning.py`, no model call) reads the newest two reports and sends one notification: the verdict, any failing check with its likely cause, and what got worse. It is a script, not an agent job, because an unattended agent cannot get its file reads approved; the first version failed for that reason. For a fuller explanation, ask the `poltergeist` agent in a chat. |

The probe itself (`backend/haunt.py`) has its own small WebSocket client, so there is nothing to install. It also runs alone:
```bash
python3 backend/haunt.py --url https://your-server --phones 50
```

## Install
Needs Kiro Crew and Node.js 22 or newer (only to rebuild the page; the built page is included).
```bash
kirocrew app install /path/to/possessed-poltergeist
kirocrew app enable poltergeist      # Crew asks you to trust a third-party app first
```
If Crew says the app requests permissions, approve them on the app's page (the page calls its own backend and the nightly job needs the schedule grant). Open the **Poltergeist** page in the dashboard, enter your server's address, and press **Haunt now**. The daily haunting runs from 02:00 local time (and catches up if the computer was off then); the morning report is at 10:30. Change the haunting hour in `~/.poltergeist/config.json`, or the report time in `app.json`.

Reports and settings live in `~/.poltergeist/` (set `POLTERGEIST_DATA` to move them): `latest.json`, `config.json` and `reports/`.

## Safety
- It talks only to the address you enter, and only the PossessionKit protocol. The address must be a plain host name with an optional port (no login, no odd characters).
- Load is bounded: 2 to 200 simulated phones, 2 to 60 seconds. Only point it at a server you own.
- The backend listens on `127.0.0.1` and sits behind the dashboard's sign-in.

## Develop
```bash
python3 -m unittest discover -s tests -v          # unit and API tests
POLTERGEIST_TEST_URL=https://your-server python3 -m unittest discover -s tests -v   # also haunt a real server
cd ui && npm install && npm run build               # rebuild dist/index.mjs
python3 tools/make_icon.py                          # redraw the store icon
```

## Layout
```
app.json                 manifest
agents/poltergeist.json  the agent
skills/haunting-playbook the skill
backend/haunt.py         the probe (WebSocket client, checks, report)
backend/store.py         settings and reports as JSON files
backend/server.py        the service Crew runs
ui/                      the dashboard page (React, built to dist/index.mjs)
tests/                   unittest suite
```

## Licence
MIT. See [LICENSE](LICENSE).
