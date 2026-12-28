# Support Tide: notes for whoever changes the code

Startup and the Dev Container are in the [README](README.md), what the app does is in the [guide](docs/GUIDE.md), what has changed is in the [CHANGELOG](CHANGELOG.md). How a piece of code works, and why, is in its comments: read them before changing it. Here there is only what one file alone cannot tell: the rules that apply everywhere, the choices already made, what we know about Freshdesk and, at the end, the [known limits](#known-limits).

## Constraints
- **Only GET towards Freshdesk**: the client blocks the other methods (`backend/tests/test_readonly.py`). The app writes only in `data/`, and its API accepts writes only from the page itself: a new one needs `_json_write_guard` or `_delete_guard`.
- **One server per database**: the sync runs in the process and the database is SQLite. For a separate trial use another port, a different `DB_PATH` and an empty `FRESHDESK_API_KEY=`. When starting from a copy of the database, copy only the `.db`, without the `.db.key`: otherwise the key saved from the page works there too. The Dev Container has its own folder, `data-dev/`, set with `DB_PATH`: whatever the app saves must stay next to the database, so that deleting the folder is enough to start again.
- **Statements that belong together go in `with db.transaction(conn)`**, and so does a check on which a write depends (is the user still an administrator?): two people, or the server and an import, write at the same moment. A single statement is saved on its own, there is no `commit()`. Inside it no requests to Freshdesk and no password hashes: whoever else writes is waiting.
- **The schema does not upgrade itself**: `db.connect()` creates the tables only in an empty file. Whoever changes a table must think about the databases already in use.
- **The table `work` is computed, not downloaded** (`_save_work`), and the pages only read it: without it a page took 15 seconds. Whoever changes `_EVENTS`, `_save_work` or a rule they depend on must also have it computed again in the databases already in use.
- **Rows are read with `_rows`**, never one by one: with several people connected it would take seconds instead of milliseconds.
- **Speed is measured, not guessed**, with `backend/tests/bench.py`, also with 20 people at once and ten times the tickets (`--scale 10`). A change made for speed stays only if the numbers move well beyond those of a version against itself. A page must answer within one second.
- **Never in git**: `.env`, `data/`, `data-dev/`, `certificates/`. The hooks in `.githooks/` block `.env` files; `run.sh` and `test.sh` turn them on, if `core.hooksPath` is not already set.

## Structure
- `backend/app/`: the whole API is in `main.py`, the queries are in `db.py`, the quota is in `freshdesk.py` (`RateLimiter`) and `sync.py`. `backend/scripts/`: the import, and what `./run.sh --backfill` and `--admin` run.
- `frontend/src/`: Vue 3, TypeScript, Vite, Tailwind, ECharts. `api/types.ts` is the contract with the server, to be kept in line with `main.py` and `stats.py`.
- `docker/`: everything for a server, with its own `.env`. The `.env` in the main folder is only for `run.sh`; the `Dockerfile` stays there because it needs the whole project.
- `docs/images/`: made-up data only, never from a real account.
- **The URL** holds the period, the open agent and, in Activity, who received the handovers: a copied link contains nothing else. The browser remembers the selection of agents, Selected/All, "Include unassigned", the chart type and the theme; the other filters are lost on reload. Addresses are in English only, whatever the language of the page.

## Commands
In the Dev Container, with `dc` in front (see the README):
- `./test.sh`, or a single file: `./test.sh tests/test_work.py`
- `frontend/node_modules/.bin/pyright` (types of the server)
- `npm --prefix frontend test` and `npm --prefix frontend run check` (types and build)

**Trials never write in the project folder**: the running server serves `frontend/dist` at once, and a new interface with the old backend breaks the page. `run check` builds in `/tmp`. For a trial with `./run.sh`, which builds in `frontend/dist`, copy the project to a new folder (`mktemp -d`), without `.env` and `data/`. To see a change in the running server: `npm --prefix frontend run build`, and a restart if the backend changes too. `.venv` is only valid where it was created: when moving from the container to the system, delete it.

## Versions and image
- **Every version is written exactly**, so that nothing changes unless someone decides it. nginx and Traefik in `docker/` are examples: their tags move on purpose.
- **Python libraries**: write the version in `requirements.in` or `requirements-dev.in`, then run the command at the top of both `.txt` files from `backend/`. Never edit the `.txt` by hand. The image only installs `requirements.txt`.
- **[Renovate](.github/renovate.json) proposes the updates and never merges them**: libraries and actions 3 days after they come out, because a hacked package is often found out within days, base images and security fixes at once. The packages needed by ours move only with them, or for a security fix: refreshing them all would skip the 3 days.
- **What Renovate cannot read, it skips without saying so**: the options of the command in the `.txt` files need the `=`, and in the workflows the versions of Python and Node are written in the step itself, never in a matrix. A new Python for the Dev Container, such as 3.16, is part of the name of its image and is written by hand.
- **The image is reproducible**: the same commit gives the same digest, and the checks prove it. This is why there is no `apk upgrade`: the security fixes of Alpine arrive with the digest of the Python image.
- The image is Alpine and the Dev Container is not: tests that pass there do not prove that the image works. The checks do: they start it, on Intel and ARM. They also check the types of the interface, which the image does not, and **open every page of that image in Chrome** with made-up data (`frontend/browser.mjs`): a page that builds can still stay blank, or have a label without its field. A new page goes in its list, or a test fails.
- **Pyright checks the types of the server and of its tests**, with the rules in `pyrightconfig.json`. It is among the npm packages because that is the official one: the one on PyPI belongs to the community and downloads the other by itself, outside our fixed versions. If it is wrong about a line, write `# pyright: ignore[rule]` there: do not turn off the rule for everyone.
- **A new check goes in a job that already exists**: the rules of `main` on GitHub list the required jobs by name, and a pull request can be merged even if a job that is not in the list is red.
- **Green checks must be enough to merge an update of Renovate.** What they do not try: the Dev Container, the two proxies, whose files are only read, and the real Freshdesk, which the tests simulate. Whoever changes one of these tries it by hand.

## Calculation rules
**The definitions are in the guide**, in [What the numbers mean](docs/GUIDE.md#-what-the-numbers-mean) and [Waiting customers](docs/GUIDE.md#-waiting-customers). Here there are the names used in the code and what is easy to break.

- **Messages**: only those the customer can read count. A private note counts too when the customer was among the recipients (`replace_conversations`).
- **First touch** is `taken` or `new`, **follow-up** is `old`. **Worked** = distinct tickets per day; week and month add up the days.
- **Bot reply approved** (`_EVENTS`): a ticket worked, not a reply, once per ticket.
- **Typical day** (`_typical`): for several agents together it is not the sum of theirs, because they are rarely all there (`_typical_together`).
- **Averages**: work and days are counted only from `complete_since` (`_average_from`), or incomplete months would lower them. Totals are always those of the whole period, with the work done on days off.
- **Handovers** (`_HANDOVERS`): if between two agents the ticket is unassigned or goes through the bot, it is still one handover, from the first to the second.
- **Open** = status 2, which an account can give another name. **Waiting customers** (`api_waiting`): the wait starts from the first unanswered message; reminders do not reset it, an internal note does not end it. **Stalled** = `STALE_DAYS`, in `frontend/src/lib/waiting.ts`.
- **Long-running tickets** (`LONG_DAYS` in `stats.py`) explain why someone with low numbers may have worked a lot. It is a list of tickets: no totals per person.
- **Bots** are excluded everywhere, also from the history already imported, and so are the tickets assigned to them (`BOTS`, `NOT_BOT`, `COUNTED`). The work of agents always counts.

Choices already made: no first response time, internal notes, closed tickets or scores as a metric. Absences of a single agent (holidays, part-time) are postponed by choice: only on request.

## Interface choices
The app answers two questions: in the morning, who has customers without a reply for days; at the end of the day, what everyone has done. Whatever does not serve this must not be added.

- **Activity** is the only page about the work done: it replaced two pages, Today and History, which must not be split again. Also removed on purpose: ranking, pie chart, choice of the metric.
- **One style for every page**, forms included: the content reaches the right edge of the header, the entries are rows with a thin line between them, and a button is as wide as its text. For a form use `FormRow.vue`, never a grid or a width of its own: the name on the left, the field at the right edge, one short sentence under it. The rest goes in the ⓘ, with the name in `.env`: with everything visible, names and fields were lost in the text. The border of a field has its own color (`--edge`), measured by a test: the thin lines are too light to say that something can be changed there. Only the sign-in card is different, because it is narrow.
- **Column on the left**: the agents in the pages about the work, and in those about the account and the server `ManageNav.vue`, with the same entries as the user menu. What is open is always marked, the part of the Settings too. The Calendar has neither.
- **Agents sidebar**: choosing an agent must always change what is shown, so the pages where it would change nothing do not have it. No selection = everyone. Only while a saved group is being edited the same list ticks the agents of the group, and the page stays as it is: a second list next to it was confusing.
- **Chart type**: a choice exists only where it helps to compare agents. Bars and Heatmap remain the initial view.
- **Names**: "Stalled customers" ("Clienti senza risposta" in Italian) are only those beyond `STALE_DAYS`, "Waiting customers" are all of them. The sync is called "update" in the page and in the guide ("aggiornamento" in Italian), never "sync". Freshdesk statuses are shown in the language of the page.
- **User menu**: a new page for administrators goes in its "Server" group and in `ManageNav.vue`; the top bar keeps what everyone needs. "Source code" is required by the license (AGPL, section 13) and must not be removed.
- **"Updated at…" and "paused"** stay visible during an import too: that is when one wants to know if the updates go on. The import has its own place, at the top right.
- **Icons** are there when they show at a glance what something is for, never as decoration: all from `AppIcon.vue`, and with `data-tip` or `title` if there is no text next to them. The mark of the app is the same drawing in `index.html`, `AppLogo.vue` and `docs/images/logo.svg`. It is blue: in this page green means that all is well.
- **Themes**: three light and three dark, in pairs, no more: another one must replace one of these. Slate is the default, Mist and Deep sea have the header and the agents on a band (`--shell`), Paper and Lighthouse are the warm ones. The picker is in the top bar because there the page behind is the preview; in the Account page it would not be seen. The colors are only in `style.css`, also for the small drawings of the picker, and the canvas of the charts reads them from there. A new theme = a palette there, its id in `THEMES` (`useTheme.ts`) and its name in every language. Its contrast is measured by a test; the colors of the data are shared by the three themes of a group, and are to be tried with a color blindness validator on all three.
- **Every page must stay usable at the width of a phone** (390px). A table inside a card adapts to the width of the card (`@container`, as in `OperatorTable.vue`), not of the window, because the agents sidebar takes part of it.

## Languages
- **All the texts of the interface are in `frontend/src/i18n/`**: `en.ts` is the reference and the default, `it.ts` the Italian. A text missing in a language fails the build, an error without a translation fails a test. A new language = a file there, a line in `LANGUAGES` (`language.ts`) and one in `index.ts`.
- **Texts must be clear at the first reading**, in every language. Short, full sentences, also in a tooltip, with one idea each: what happens, then what to do. When something is missing, say when it will be there. No figures of speech ("in mano") and no fine print: how a number is calculated goes in the guide. Each language is written on its own, not translated word by word.
- **The same thing has the same name everywhere**, such as "Open now" and "Aperti ora". Use the words people know from other programs: changes "vengono applicate", 2FA "si disattiva", users "accedono" (not "valgono", "si toglie", "entrano"). Something is "included" in a number or "excluded" from it, "incluso" or "escluso" in Italian.
- **The server never sends sentences for people**: it sends codes and numbers, and the page translates them. Errors are `ApiError` (`errors.py`); those that only a wrong API call can cause stay `HTTPException`.
- Always in English, for everyone: logs, terminal, CSV, technical error details and the temporary name "Agent 123", given to agents Freshdesk does not list.
- **The language is chosen when the page loads**, and changing it reloads the page: so module-level constants can hold texts.

## Access
**In the app**
- **Closed unless declared open**: `_authorize` in `main.py` applies to the whole app, so a new endpoint is protected from the start. Without a session there are only `POST /api/login` and `GET /api/health`; everything that is not GET is for administrators, except `/api/logout` and `/api/me/...`. A **read** reserved to administrators must instead be added there, like `/api/users` and `/api/settings`. `/api/status` answers everyone, but the technical text of the errors and the import only reach administrators.
- The interface hides the controls with `isAdmin`, but the server decides. The files in `frontend/dist` are public: no data in there.
- **Heavy requests**: a new endpoint that reads the work of a period needs both `HEAVY` and `shared`. Never `shared` on an answer that depends on who asks.
- **`/api/health` never reads anything on request**, because it is open to everyone. It does not include the sync: with Freshdesk down or the quota finished the app is healthy. The check of the container is the same line in `Dockerfile` and in the compose files.
- **The app holds on its own, without a proxy**: `connections.py` closes the connections left open without using them, `max_body_size` refuses a body over 64 KB. Do not use `--limit-concurrency`: it refuses everyone, not only whoever is attacking.
- **It answers only to known names**, against DNS rebinding: `localhost`, `127.0.0.1`, `[::1]` and `ALLOWED_HOSTS`. Outside the container it listens on `127.0.0.1`; in the container `BIND_HOST=0.0.0.0`, but the port is published only on `127.0.0.1`.

**Passwords and secrets**
- **Attempts: never a block tied to the user name**, or whoever knows a name could lock that person out. The limit is on the browser or on the address (`who_tries`). A successful sign-in does not reset the errors, or whoever has an account could try other people's forever. When the password changes, sessions are deleted, not expired: an expired one still marks a known browser, with a counter of its own.
- **Checking a password takes time**, and meanwhile someone may change it. Whoever adds an operation that starts from a verified password must check again before saving, as `set_password` and `api_login` do.
- **A copy of the database alone opens nothing**: it holds only hashes of passwords, tokens and recovery codes, and the secrets of the API key and of 2FA are in files next to it, `support-tide.db.key` and `totp.key`.
- **Never in the log**: passwords, the API key and unknown user names, because people sometimes type the password in the wrong field. The API key is never in the replies either.
- **Considered and left out**: an `admin` without a password at the first start (on a server the first person to open the page would get in), HSTS (it would also apply to the other services with the same name), asking for the password again to create an administrator, temporary passwords that expire.

**On a server**
- **Three installations**, in `docker/`: `compose.yaml` is the app alone, the other two add nginx or Traefik. Each file is complete on its own, so that whoever installs reads only one: the part of the app is repeated, and `test_docker.py` fails if the copies differ. The file is chosen with `-f`, not from `.env`.
- **What must last is in folders next to them**, never in Docker volumes: `data/` for the app, `certificates/` for the proxy, separate so that the app cannot read the private key. The rest of the container is read-only, except `/tmp`: whatever the app writes must go in `data/`.
- **Only official images and modules** of the projects themselves, never community ones: if abandoned, we would have to maintain them. This is why there is no Caddy: its limit on the requests is a separate module.
- **The limit on the requests is in the proxy, not in the app**: `docker/nginx/default.conf.template`, `docker/traefik/dashboard.yaml` and the two examples in the guide must keep the same numbers. The peak is high because 20 people behind one address, opening the page together, ask for about 400 files and answers at the same moment. Traefik forgets a visitor after a second or two, and then accepts another 600: tried, the others do not notice.
- **`X-Forwarded-For` is trusted only from the network in the compose file** (`FORWARDED_ALLOW_IPS`), and a made-up one gets around the limit on sign-in attempts. This is why `run.sh` uses `--no-proxy-headers`, our proxies send only the address they see, and the network has `enable_ipv6`: without it IPv6 visitors would appear as its gateway, which the app trusts.

## Sync, quota and backfill
**What we know about Freshdesk**, not all of it documented
- **The quota applies to the whole account** and is shared with the other integrations. The only limit seen so far, on one account in December 2026, is 3,000 requests an hour, none per minute or per kind of request. Freshdesk is moving the accounts to a limit per minute, also with lower ones for the list of tickets: total and window are read from the headers, so nothing here must assume an hour. `MAX_REQUESTS_PER_MINUTE` (120) is our own choice.
- **Every request costs 1 credit**, even a failed one: 1 per 100 tickets listed (2 with `stats`, in the backfill and after a pause of over an hour) and 1 for each ticket whose replies must be read.
- **The list is by last update**: if a ticket already listed is updated, the others shift and one would be lost silently. Every request starts again from the last `updated_at` seen, never from "page 2".
- **Deleted and spam tickets** disappear from the list and from the search without any warning. Asked for by number they answer 200 with the previous status and `deleted` or `spam` set to `true`, not 404. This is why `sync_open` checks the open ones every 30 minutes. Their replies answer 200 too. A ticket that does not exist answers 404, and so does an archived one.
- **`/agents/me` says which tickets the owner of the key can see** (`ticket_scope`: 1 all, 2 those of their groups, 3 their own), and every key can ask. Only 1 is accepted (`check_scope`). 2 and 3 come from the documentation: never seen on a real account.
- **A 403 on the replies is about the key**, not the ticket: a ticket is skipped only if in the same cycle another one can be read (`sync_conversations`), or its replies would be missing without anyone knowing. Never seen on a real account.
- **A ticket merged into another one** keeps only a private note: its messages are in the other one, so they count once.
- The search returns 300 tickets at most. Those closed and untouched for 120 days are no longer listed.
- If the API key does not belong to an administrator, `/agents` answers 403: the names come from `/agents/autocomplete`.
- After a forward with the customer in copy, all the following emails are recorded as private notes.

**Our choices**
- **One rule for sync, backfill and "Refresh agents"** (`RateLimiter`): `QUOTA_RESERVE_PERCENT` always stays free, or `QUOTA_RESERVE_OFF_HOURS` outside `WORK_HOURS` and on non-working days. The backfill stops earlier, by `SYNC_PERCENT`, or the updates would stop until the next hour.
- **The ring in the page** has its notch where the updates stop (`stop`), not at the `reserve`, which outside `WORK_HOURS` goes down during the hour and looked wrong. Its color depends on how close the requests left are, whoever has used them. It must tell a refusal of Freshdesk (`refused`) from our own pause. Server and import each save their own pause (`_save_quota`), or it would jump between red and blue.
- **The backfill is a separate process**, started and stopped by the server (`backfill_job.py`): in the same process `_lock` and `limiter` would stop the sync for its whole duration. It stops with **a single** SIGTERM: at the second it exits without saving.
- **Only the start day is chosen**. No end day: Freshdesk lists by last update, so tickets updated later would be missing, and `complete_since` is a single day and would not show the gaps.
- **The nightly check** (`nightly_check`) is a second look at the last two weeks, not a way to read everything again: `agent_responded_at` and `requester_responded_at` say if the last message of each side is there. On a real account they matched the messages, except in a few tickets: those merged into another one, read again every night for nothing, and some, often forwarded, where our last message is later than their date: if that one were lost, the check would not see it. A history of the statuses was considered and left out: the work is counted from the replies, which keep their date.
- **Verified data** (`complete_since`): from that day on the database has all the tickets and their replies. It moves only when the list is finished and there are no replies left to read (`complete_pending`).

## Settings
- **Precedence**: page, then `.env`, then default value. `load_settings()` is the one to use: `get_settings()` without arguments only sees `.env`. In `main.py` `settings` is replaced at every save: do not copy it elsewhere. An import already started finishes with the previous ones.
- **A new entry** must be added to `config.py` (`EDITABLE`), `SettingsIn`, `SettingsPage.vue`, `.env.example`, the texts (`settings.fields` in `i18n/`: `help` is the visible sentence, `tip` the ⓘ) and the guide. Left out of the page on purpose: `DB_PATH`, `ALLOWED_HOSTS` (a mistake would lock everyone out) and `ADMIN_PASSWORD`.
- **Working days**: `WORKDAYS`, then `HOLIDAYS`, then the Calendar exceptions, which win. Everything that counts days gets the three together from `workdays.day_kinds`.
- **Public holidays**: a new list needs an official source to test it against: ours are the law for Italy and the United States, gov.uk for England. Days moved from a weekend follow the law of the country, not `WORKDAYS`. A new holiday code needs its text in every language. No days written as MM-DD, removed on purpose: whatever is not in a list goes in the Calendar, every year.
- **`WORK_HOURS` is only for the quota and the nightly check**: averages and waits count whole days. Whole hours only.
- **Domain and time zone are locked** once there are tickets (`_locked`): two accounts, or two ways of counting days, would mix.
- **"Check" never saves**, because nobody expects it from a check: agents read with a key that is not saved must never end up in the database. "Refresh agents" uses the saved key and does write them.

## Conventions
- **The name**: "Support Tide" where people read it, `support-tide` in addresses, images, containers and files. In Python names, where a hyphen is not allowed, `support_tide`.
- Interface, comments, commits, pull requests and documentation in plain, simple English. The interface is also in Italian: see "Languages".
- Work on a branch, with a pull request to `main`.
- **Tests**: every change to a calculation has one. Before writing a new one, extend the one that already has the same scenario. In `backend/tests/conftest.py` there are the test database, the network block, `client` (an administrator already signed in) and `logged_in()`, which creates the others.
- **A single time zone, `TIMEZONE`**, in the browser too: the counts per day must be the same for whoever looks. In the interface the day of an instant is obtained with `dayOf`, never with `isoDay(new Date(...))`, which uses the browser's time zone.

**Documents**: README, AGENTS, CHANGELOG and `docs/GUIDE.md`, no other md files.
- **The guide**: every pull request that changes a calculation or what people see updates it.
- **The CHANGELOG**: every pull request, except those of Renovate, adds a few lines under the version not released yet: what changes, why and what was removed.
- **The README** is for people and stays short: what is in the guide is not repeated.
- **AGENTS**: a choice, something postponed, a new limit. If a comment next to the code is enough, it goes there and not here.

**Releases**
- **To make one**: a pull request that changes the version, only in `backend/app/__init__.py`, and turns the title of its section in the CHANGELOG into exactly `## X.Y.Z`. After the merge `release.yml` publishes image, tag and release, with that section as the text: its links must be complete addresses. With any other title, such as `## X.Y.Z, not released yet`, nothing comes out. If it fails halfway, run it again: it starts over as long as the tag does not exist. If it says that the image cannot be read, make the package public in its settings on GitHub, then run it again.
- **A pull request that changes `release.yml`, `cleanup.yml` or the version gets a rehearsal**: the same jobs on the same machine, because the checks do not run them. The release copies the last image among the trial ones and makes a draft, then deletes it; the cleanup only lists what it would delete. A new step in those files needs its rehearsal too. This is why the release job can write in the repository also from a pull request, but never from a fork.
- **Servers get an update only with a release**: merging a pull request of Renovate is not enough. After a security fix, make a new version right away.
- **Two packages on ghcr.io**: `support-tide` only for the releases, never cleaned up; `support-tide-preview` for the tests, `pr-N` and `main`, deleted after 30 days. A release copies the image already tested: it does not build it again.
- **A trial image shows where it comes from** after the version, such as `0.5.1 main 827acdf` (`PREVIEW`, written by `checks.yml`). The image to release must not: `checks.yml` recognizes it with the same rule as `release.yml`, so whoever changes one changes the other.
- **The compose files in `docker/` download `support-tide:latest`**, while whoever updates takes them from `main`: a change there must also work with the last released image.

## Known limits
- The week always starts on Monday, whatever `WORKDAYS` says: for those who work from Sunday to Thursday averages and waits are right, but in the periods and charts by week Sunday goes with the days before it.
- Handovers between colleagues are exact only from the day recording started: before that they are estimated, on the low side.
- If the first action on a ticket is a forward with the customer in copy, and the customer has never written by email, the following replies may not be counted. Looked for on a real account: no case in the 10 tickets that looked like it.
- Whoever tries passwords from the same address can make people signing in from a new browser wait 15 minutes.
- With Compose, whoever already has access to the server can make up `X-Forwarded-For`: the proxy and another program come from the same address. The same applies if someone's own proxy forwards the header without adding the address: the app cannot notice, which is why the guide says so.
- With rootless Podman the published port hides the addresses: all visitors share the same limits.
- The installation on a server does not start if IPv6 is removed from the kernel (`ipv6.disable=1`). Turning it off with `sysctl` is fine.
- **Never seen or tried**: the renewal of the HTTPS certificate (the first one, from the real Let's Encrypt, works), Firefox and Safari, an attack from many computers, a real power cut.
