<img src="docs/images/logo.svg" alt="" width="72" align="left">

# Support Tide

Self-hosted, read-only dashboard for Freshdesk: see at a glance **which customers are waiting for a reply** and **how the team's workload is going**.

![Activity: the numbers of the week and the work of each agent](docs/images/activity.png)

> 📖 **[Read the guide](docs/GUIDE.md)**: every page, number and setting explained.
> [👤 For everyone](docs/GUIDE.md#-for-everyone) · [🔧 For administrators](docs/GUIDE.md#-for-administrators)

## 🎯 What it is for
It helps whoever coordinates support to answer questions like:

- in the morning: who has customers without a reply for days?
- at the end of the day: was it really heavy, and what did everyone do?
- is the load well distributed? Is it changing?
- which tickets go from one colleague to another?

It is not a ranking: a single ticket can take a whole day, and phone calls or work outside Freshdesk are not visible.

| Page | What it shows |
|---|---|
| 📈 **[Activity](docs/GUIDE.md#-activity)** | everyone's work in a day, a week, a month, a year or between two dates, with charts to compare the agents, a typical day as reference, the hours of the day, handovers between colleagues, long-running tickets and CSV export |
| 🎧 **[Agent](docs/GUIDE.md#-agent)** | click a name: days, hours, handovers between colleagues, list of tickets |
| ⏰ **[Waiting customers](docs/GUIDE.md#-waiting-customers)** | open tickets where the customer wrote and nobody has replied |
| 📆 **[Calendar](docs/GUIDE.md#-calendar)** | working days, closures and half days |
| 🧩 **[Settings](docs/GUIDE.md#-settings)** | connection to Freshdesk, working days and public holidays, automatic accounts to exclude, frequency and quota (administrators only) |

The page is in English or Italian: each user chooses from the top-right menu.

![Waiting customers: who has been without a reply for days, and who has them](docs/images/waiting.png)

*The people and the tickets in the pictures are made up.*

## 🔄 How it works
```mermaid
flowchart LR
  F[Freshdesk] -->|read-only| S[Python server]
  S <--> D[(SQLite in data/)]
  S -->|/api| B[Page in the browser]
```
Every minute the server downloads from Freshdesk the tickets that changed and their replies, saves them in a local database and calculates the numbers from there. As long as it is running it collects data, even with the page closed.

🔒 **It never writes to Freshdesk**: any request other than a read is blocked before it leaves. Groups, calendar, settings, users and imported history are saved only in the local database.

## 🚀 Quick start
You need git, Python 3.11 or later with `venv` (on Debian and Ubuntu: `apt install git python3-venv`) and Node 26 LTS (22.18+ and 24.11+ work too). To avoid installing them, use the [Dev Container](#-developer-guide) or [Docker](docs/GUIDE.md#-installing-on-a-server).

```bash
git clone https://github.com/francio87/support-tide.git
cd support-tide
./run.sh                          # then open http://127.0.0.1:8000; stop it with Ctrl+C
```
1. Sign in as `admin` with the temporary password shown in the console, and choose your own.
2. In **Settings**, in the top-right menu, check the time zone (it cannot change later) and enter the Freshdesk domain and API key. Or, before starting, in the `.env` file: `cp .env.example .env`.

What to do next, from importing the history to adding users: [First start](docs/GUIDE.md#-first-start). To use it with a team: [Installing on a server](docs/GUIDE.md#-installing-on-a-server), and [which personal data it keeps](docs/GUIDE.md#-personal-data). Later on: [Updating](docs/GUIDE.md#-updating) and [Backup and moving to another computer](docs/GUIDE.md#-backup-and-moving-to-another-computer).

## 🔧 Developer guide
The Dev Container already has everything. On your computer you only need the [Dev Container CLI](https://github.com/devcontainers/cli) and Podman (or Docker).

**1. The `dc` command**, to add to `~/.bashrc` and use from the project folder:
```bash
# With Docker: remove "--docker-path podman" and write docker instead of podman
dc_port() {  # the first port from $1 on that no program is using and no container has, not even a stopped one
  local p=$1
  # ss, and not a trial connection: on some computers it succeeds on every port, even with nothing there
  while [ -n "$(ss -Htln "sport = :$p")" ] || podman ps -a --format '{{.Ports}}' | grep -q ":$p->"; do p=$((p + 1)); done
  echo $p
}
dc_info() {  # the addresses, after dc up and when dc bash opens
  local c=$(podman ps -q --filter "label=devcontainer.local_folder=$PWD")
  [ -z "$c" ] || printf '%s\n' '' \
    "  Dashboard     http://$(podman port $c 8000)" \
    "  npm run dev   http://$(podman port $c 5173)   only while it is running" ''
}
dc() {
  local mine="label=devcontainer.local_folder=$PWD" c
  case "${1-}" in
    up)  # the ports are chosen when the container is created, then they stay the same
      DC_PORT=$(dc_port 8000) DC_UI_PORT=$(dc_port 5173) devcontainer up --docker-path podman && dc_info ;;
    stop)  # first the server, which saves the import in progress (15 seconds at most), then the container
      c=$(podman ps -q --filter "$mine")
      [ -n "$c" ] || { echo "Nothing to stop: no Dev Container is running in $PWD"; return 0; }
      podman exec $c pkill -f uvicorn && podman exec $c timeout 15 pidwait -f '[u]vicorn'
      podman stop $c ;;
    down)
      dc stop
      c=$(podman ps -aq --filter "$mine")
      [ -z "$c" ] || podman rm $c ;;
    '') printf '%s\n' \
      'Usage: dc <command>, from the project folder' \
      '' \
      '  up         Start the dashboard. The first time, create the container too' \
      '  stop       Stop the dashboard, keep the container' \
      '  down       Stop the dashboard and delete the container. Your files stay' \
      '  <other>    Run it inside the container, e.g. dc ./test.sh or dc bash' ;;
    *)
      [ "$*" != bash ] || dc_info
      devcontainer exec --docker-path podman "$@" ;;
  esac
}
```

| Command | What it does |
|---|---|
| `dc` | shows the help |
| `dc up` | starts the dashboard and shows its address, usually http://127.0.0.1:8000. The first time, it creates the container too |
| `dc stop` | stops the dashboard, keeps the container |
| `dc stop && dc up` | restarts everything, e.g. after `git pull` or a change to `.env` |
| `dc down` | stops the dashboard and deletes the container. The project files stay |
| `dc bash` | shows the addresses and opens a terminal in the container |
| `dc tail -f data-dev/startup.log` | shows the server messages |
| `dc stop && rm -r data-dev && dc up` | starts again from an empty installation: it deletes tickets, users, settings and logs |

**2. First start**: `dc up`, then `dc cat data-dev/startup.log` for the temporary password of `admin`. Domain and API key as above.
- Everything the dashboard saves is in `data-dev/`, separate from the `data/` of `./run.sh` and never in git. A `DB_PATH` in `.env` does not count here.
- If `dc up` stops with an error or the page does not open, the reason is on the screen or in `data-dev/startup.log`. Then `dc stop && dc up` tries again: whatever is missing is installed again.
- The name of the project folder is also the name of the container: only letters, digits, `.`, `_` and `-`, no spaces.
- To keep two branches on together, use two folders with different names, each with its own `dc up`: the second one takes the next free ports, such as 8001. Signing in to one signs you out of the other: open the second in a private window. Do not give both the same API key, or they use twice the quota.
- With Podman, the warnings `SHELL is not supported for OCI image format` are normal: they come from the Dev Container CLI and change nothing.

**3. Changing the interface** (`frontend/`), with the dashboard running:
```bash
dc npm --prefix frontend run dev -- --host 0.0.0.0   # on the second address shown by dc up and dc bash, updates at every save
```

**4. Changing the server** (`backend/`): first stop the program, while the container stays on, then start it in the terminal.
```bash
dc pkill -f uvicorn
dc .venv/bin/python -m uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir backend
```
It restarts by itself at every save and stops with Ctrl+C. To go back to the normal start: `dc stop && dc up`.

**5. Before a pull request**
```bash
dc ./test.sh                            # server tests
dc frontend/node_modules/.bin/pyright   # types of the server
dc npm --prefix frontend test           # interface tests
dc npm --prefix frontend run check      # type check and build, in /tmp: the running dashboard does not change
```
In the same pull request, add a few lines to the [CHANGELOG](CHANGELOG.md) and, if what people see changes, update the [guide](docs/GUIDE.md).

The rules of the code, the choices already made and the known limits are in [AGENTS.md](AGENTS.md), written for AI assistants but useful to anyone.

## 📄 License
Copyright (C) 2026 francio87, margit86

Support Tide is free software: you can use it, change it and share it under version 3 of the [GNU Affero General Public License](LICENSE). It comes without any warranty. If you change it and let other people use it over a network, you must offer them the source code of your version: the link is at the bottom of the user menu, `SOURCE` in `frontend/src/App.vue`.

Support Tide is an independent project: it is not affiliated with Freshworks, nor endorsed by it. Freshdesk is a trademark of Freshworks Inc.
