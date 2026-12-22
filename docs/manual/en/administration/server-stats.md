<!-- covers:  -->
# Server stats

Server stats is a small live window that shows how healthy the server is right now: how busy it is, how fast it answers, how much memory it uses, and whether anything is failing. It is a tool for the developers of edablo on the hosted service. A self-hosted installation does not have it.

## Who sees it

Only a **developer**, and only where the developer tools are switched on: on a development tenant, or on the beta build of a client tenant when the person is also its owner. Everybody else never sees the button. On a narrow screen (a phone or a small tablet) the button is hidden too; open edablo on a wide window.

## How to open it

![The Server stats window](../../../screenshots/admin-server-stats.png)

The picture shows invented numbers.

Look for the pulse icon in the top bar, among the developer buttons. Next to the icon the button shows three short numbers that you can read without opening anything:

| Number | Meaning |
|---|---|
| `3/20` | database connections in use out of the maximum |
| `212 MB` | memory the server program holds |
| `140 ms` | the slow tail of answer times (p95) |

The colour of the button follows the worst signal in the window: grey is fine, amber is worth a look, red needs attention. Hover over the button to read the reasons.

Click it to open the window. The window can float, or dock to the left or right edge of the screen. It remembers its position for you. It closes only with the X or with Esc, so you can click around in edablo and watch the numbers move. It refreshes every 2 seconds while open, every 10 seconds while closed, and pauses on a hidden browser tab.

At the top of the window you see how long the server has been running ("up 3h"). **Every counter restarts at zero when the server restarts.** If there was no update for a while, the title says so, and the colour turns amber or red: a frozen server cannot report that it is frozen, so the browser notices the silence.

A line **Worth a look** or **Needs attention** appears under the title when something is off, and lists the reasons.

## The two buttons in the title bar

- **?** explains every line in plain words, under the line itself. The choice is remembered.
- **Copy** copies the full snapshot as text. Paste it into a message to whoever supports your installation, or into a chat with your AI assistant.

## The sections

**HTTP.** Every click in edablo sends a request. *In flight* is how many are being handled this moment (with the busiest moment since the restart). *Requests / s* is how fast they arrive now and on average over a minute. *Latency* is how long they take, counted over the last few minutes only: p50 is the typical request, p95 the slow tail, one in twenty. Judge by p95; the average hides what annoys people. *Responses* counts answers since the restart: 4xx means the request was wrong or not allowed (often normal), 5xx means the server broke and should stay at 0.

**DB pool.** A fixed set of ready connections to the database that requests borrow. *In use* is how many are busy now (and the peak). *Checkouts* is how many times one was borrowed. *Waited for slot* counts requests that had to queue because all were busy. *Exhausted* counts the times the pool ran completely dry. When edablo seems to hang, look here first.

**Process.** The server program itself. *RSS* is its memory, shown as a bar against its limit: at the "high" mark the system slows it down and at "max" it stops it. *CPU* is the share of one processor core. *Event-loop lag* is how late the server is to its own alarm clock: near 0 is healthy, hundreds of milliseconds mean something blocks everything at once.

**Host.** The whole machine, which the database and other programs share. *Load 1/5/15* is the average number of tasks waiting for the processor over 1, 5 and 15 minutes. *RAM available* is free memory. *SSE streams* are the open live connections that refresh tables without a reload, roughly the number of open edablo tabs.

**Tenants.** The same traffic split by client: requests, the slow tail, open live connections, failed requests and how long ago the client was last active. "system" means internal requests that came without a client address.

**Slow endpoints (by total time).** The addresses where the server spends most of its time, ranked by count times duration. This is where to look, not merely what felt slow once.

**Recent errors.** Failed requests since the restart, newest first. Red (5xx) means the server broke; this list should be empty. Amber (4xx) means a request was rejected or not found, usually harmless: a link that went stale, a call without a token.

## What is normal and what is alarming

| Sign | Normal | Look closer |
|---|---|---|
| p95 latency | under 800 ms | above 800 ms for minutes; red above 2.5 s |
| DB pool in use | well below the maximum | above 80% of the maximum; red above 95% |
| Waited for slot / Exhausted | 0 | any value above 0 that keeps growing |
| 5xx responses | 0 | any; red above 5 |
| RSS | stable | creeping up for hours (a leak); amber above 80% of its limit |
| CPU | short spikes | permanently above 70% |
| Event-loop lag | near 0 | above 150 ms |
| RAM available | over 1 GB | under 1 GB; red under 400 MB |

One amber number for a moment is not a problem. A number that stays amber, or a red one, is worth a message to whoever runs the server. For the long-term view of the installation, see [Health Centre](health-center.md) and [Usage](usage.md).
