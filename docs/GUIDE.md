# 📖 Support Tide guide

Support Tide reads the tickets of your Freshdesk and shows **how much and how the agents work**. It answers two questions above all:

- 🌅 **in the morning**: which customers have been without a reply for days, and who has them?
- 🌇 **at the end of the day**: was it really a heavy day, and what did everyone do?

It is not a ranking: a single ticket can take a whole day, and phone calls or work outside Freshdesk are not visible here.

> [!NOTE]
> The dashboard **never writes to Freshdesk**: it only reads. Groups, calendar, settings and users are saved on the dashboard's own server.

| Part | Who it is for |
|---|---|
| [👤 For everyone](#-for-everyone) | whoever looks at the numbers |
| [🔧 For administrators](#-for-administrators) | whoever installs, configures and manages the dashboard |

## 📑 Contents

**👤 For everyone**
- [🔐 Signing in](#-signing-in)
- [🧭 The top bar](#-the-top-bar)
- [🔑 My account and 2FA](#-my-account-and-2fa)
- [🌍 Language and theme](#-language-and-theme)
- [👥 The agents bar and saved groups](#-the-agents-bar-and-saved-groups)
- [📅 Choosing the period](#-choosing-the-period)
- [📈 Activity](#-activity)
- [🎧 Agent](#-agent)
- [⏰ Waiting customers](#-waiting-customers)
- [📆 Calendar](#-calendar)
- [📤 Export CSV](#-export-csv)
- [🔔 Notices you may see](#-notices-you-may-see)
- [📐 What the numbers mean](#-what-the-numbers-mean)

**🔧 For administrators**
- [🚀 First start](#-first-start)
- [🌐 Installing on a server](#-installing-on-a-server)
- [🔌 Connecting Freshdesk](#-connecting-freshdesk)
- [🧩 Settings](#-settings)
- [🙋 Users and roles](#-users-and-roles)
- [📋 Managing groups](#-managing-groups)
- [🎉 Calendar exceptions](#-calendar-exceptions)
- [📥 Importing history](#-importing-history)
- [🔋 API quota](#-api-quota)
- [🤖 Bots](#-bots)
- [🔏 Personal data](#-personal-data)
- [💾 Backup and moving to another computer](#-backup-and-moving-to-another-computer)
- [🆘 Lost passwords and phones](#-lost-passwords-and-phones)
- [🔄 Updating](#-updating)
- [📜 Logs](#-logs)
- [🩺 Troubleshooting](#-troubleshooting)

---

# 👤 For everyone

## 🔐 Signing in

Open the address your administrator gave you, then enter **User name** and **Password**.

**The first time** the password you received is temporary: the page asks you to choose your own before showing anything else. Your password needs:

- at least 15 characters (128 at most) and at least one symbol, e.g. `!` `-` `@` `#`
- no spaces: several words joined by hyphens are fine
- no word of your user name longer than 3 letters, not "Support Tide", and not just a few repeated characters

Good to know:

- ⏳ **After 12 hours you sign in again**, even if you are using the page. If the session ends while you work, you find the same page again after signing in.
- 🚫 **After 20 wrong attempts in 15 minutes** the page asks you to wait, 15 minutes at most. It stops whoever is trying, not the user: nobody can lock you out just by knowing your name.
- ❓ **Forgot your password?** An administrator can reset it: you get a new temporary one. If you are the only administrator, see [Lost passwords and phones](#-lost-passwords-and-phones).
- 🚪 To leave, choose **Sign out** in the top-right menu.

## 🧭 The top bar

| Where | What it is |
|---|---|
| Under the name, on the left | how fresh the data is: "Updated at 10:31". The dot is green when all is well, yellow with "paused" when the updates are stopped because of the [API quota](#-api-quota), red when something is wrong, gray while waiting |
| **Activity**, **Waiting customers** | the two main pages |
| "120 tickets to read" | shown only when there are some, on wide screens: tickets whose replies still have to be read from Freshdesk |
| Ring with **API quota** | how many requests to Freshdesk are left in this hour. The notch is where the updates stop: see [API quota](#-api-quota) |
| 📆 icon | opens the [Calendar](#-calendar); another click goes back to the previous page |
| Theme icon | switches between light and dark; the arrow next to it opens the [themes](#-language-and-theme) |
| Person icon | the **top-right menu**: My account, Language, Sign out and, for administrators, the "Server" options. At the bottom, the version and the link to the source code |

You do not need to reload: the server asks Freshdesk for news about every minute, and the open page updates by itself. The dashboard keeps collecting data even when no page is open.

## 🔑 My account and 2FA

**My account**, in the top-right menu, is where you change your password. Afterwards, other browsers need to sign in again. On a wide screen the column on the left goes from there to the other pages about the server, for administrators.

### Two-step verification (2FA)

It is optional: besides the password, you need a code from your phone. It protects you if someone finds out your password.

**To turn it on**
1. Type your password and press **Continue**.
2. Scan the QR code with Google Authenticator or a similar app. If you cannot, type the key shown under it into the app.
3. Type the code the app shows and press **Turn on**.
4. **Save the 10 recovery codes** with **Copy** or **Download**, then press **I have saved them**. They are shown only now.

From then on, after the password the page asks for a **Verification code**: the 6 digits from the app, or a recovery code. Every code works only once.

> [!WARNING]
> Keep the recovery codes somewhere other than your phone: they are what gets you in if you lose it.

| Situation | What to do |
|---|---|
| 📱 Lost phone | sign in with a recovery code, then **My account** → **Turn off 2FA**, which asks for the password and one more recovery code |
| 🔁 New phone, or new recovery codes | **Turn off 2FA**, then turn it on again |
| 🆘 No phone and no codes | an administrator can turn off your 2FA. If you are the only one, see [here](#the-only-administrator) |
| ❌ "Invalid code, or already used" | wait for the next code; if it still fails, check that the time on your phone is right |

After 10 wrong codes in 15 minutes, or 30 in 24 hours, you have to wait.

## 🌍 Language and theme

- **Language**: in the top-right menu, English or Italian. It is saved in your account, so you find it on every computer, and it changes nothing for the others. If you never choose, the page is in English. The sign-in page uses the last language used in that browser.
- **Theme**: the icon in the top bar switches between light and dark. The arrow next to it opens the choice:
  - **Auto** follows your computer, **Light** and **Dark** are fixed.
  - Under Light and Dark you choose which theme to use for each: **Slate**, **Mist** or **Paper** when the page is light, **Slate**, **Deep sea** or **Lighthouse** when it is dark.
  - Every choice is applied at once, and the page behind shows it. With Auto you can also look at a theme that is not in use now: when you close the choice, the page goes back to the one your computer asks for.

  The browser remembers the theme, so on another computer you choose it again.

The CSV file is in English for everyone, and so are the names in this guide.

## 👥 The agents bar and saved groups

The bar on the left decides **whose numbers you see** in Activity and Waiting customers. On narrow screens it opens with the **Agents** button, and **Show results** closes it.

- **Nobody ticked = everyone is shown.** You can tick up to 8 agents to compare them.
- Every ticked agent gets a **color**, the same in all the charts.
- The number next to each name is how many open tickets they have right now.
- Search by name or email; **Select results** ticks all those found, up to 8. **Clear selection** goes back to everyone.
- The arrow at the end of the row opens that agent's [page](#-agent).
- With someone ticked, the pages have the **Selected** / **All agents** switch: a quick look at everyone without losing your selection.

**Saved groups** are lists of agents prepared by an administrator, the same for everyone:

- one click on a group selects its agents and brings them to the top; another click goes back to everyone
- the **+** next to a group adds it to the agents already selected, to compare two teams. It is available only if together they are no more than 8

The browser remembers your selection.

## 📅 Choosing the period

In Activity and Agent choose **Day**, **Week**, **Month**, **Year** or **Custom** (two dates of your choice).

- The arrows go to the previous or next period; a click on the date opens a calendar.
- **Today**, **This week**, **This month** or **This year** brings you back to now. The current period ends today and moves on by itself.
- The period is in the page address: **copy the link** to show a colleague the same period. The agents selected are not in the link.
- A day is split into hours. Longer periods are split into days, then weeks beyond 62 days and months beyond 200. A year is always split into months.

## 📈 Activity

*What was done, by whom, and how it compares with usual.*

### The numbers at the top

| Tile | When | What it says |
|---|---|---|
| **Worked** | always | tickets worked, split into **first touch** and **follow-ups** |
| **Worked per day** | several days | the average per working day |
| **Tickets created** | always | tickets opened in the period, and how many are still unassigned. With agents selected: those now assigned to them |
| **Open now** | up to today | open tickets assigned to agents right now |
| **Stalled customers** | up to today | customers without a reply for more than 2 working days. A click opens Waiting customers |

Next to the numbers:

- on a single day, **"usually 24"** tells you what a normal day looks like for the same agents
- over several days, **▲ 12%** or **▼ 5%** compares with the previous period, over the same days: 1 to 24 December with 1 to 24 November. It is missing if the previous period starts before the [verified data](#-notices-you-may-see)

### The cards

| Card | When | What it answers |
|---|---|---|
| **Work by agent** | always | Who worked how much? As **Bars** or **Columns**, with the average as a dotted line and, on a single day, each agent's typical day as a mark. A click on a name opens the Agent page |
| **Hour by hour** | one day | When was the work done, and when did tickets come in? Each ticket counts once per agent, in the hour of the first reply |
| **First touch hour by hour** | one day | Who takes on tickets, and at what time? |
| **Trend by day**, week or month | several days | Is the load changing? Work in columns, tickets created as a line |
| **Worked by agent and day**, week or month | several days | Who worked when? As a **Heatmap** (stronger color, higher number) or, with agents selected, as **Lines** |
| **Hours of the day** | several days | At which hours are we busiest? Average by weekday and hour, for **First touch**, **Replies** or **Tickets created**: useful for planning shifts |
| **Handovers between colleagues** | several days | Who receives tickets from whom? Click a row to see only that agent's tickets |
| **Long-running tickets** | always | Which tickets have taken at least 5 different days of work, and who worked on them? |
| **Details** | several days | All the numbers behind the charts, in a table to open |

In the lines, non-working days on which nobody worked are left out. On a phone, the numbers of each agent are under the bar. Handovers and long-running tickets show 30 tickets at a time: sorting covers all of them, but the search of the browser (Ctrl+F) only finds those shown.

## 🎧 Agent

*The agent's activity in the period, and the list of their tickets.* It opens with a click on a name, in any page, or on the arrow in the agents bar.

**Tiles**: **Worked**, **First touch**, **Follow-ups**, **Replies sent** and, if the period reaches today, **Open now**.

| Card | What it answers |
|---|---|
| **Trend by day**, week or month | How did the period go? By day, the horizontal line is their typical day. Click a bar to see only its tickets in the list |
| **Tickets worked** ("Tickets worked on the day" on a single day) | Which tickets, exactly? A ticket worked on several days appears once for each day |
| **Activity by day and hour** ("Activity by hour" on a single day) | When do they work? For **First touch**, **Follow-ups** or **Replies** |
| **Handovers between colleagues** | **Taken from colleagues**, **Helped colleagues** and **Passed to colleagues**, with names |

The list can be filtered by type, by part of the period and by text (subject, number or colleague), and sorted by **Most recent**, **Most replies** or **Open the longest**. It shows 30 tickets at a time. A click on a subject opens the ticket in Freshdesk, in a new tab.

The labels on the tickets:

| Label | Meaning |
|---|---|
| **First touch** | the first day this agent worked on it |
| **Follow-up** | they had already worked on it on an earlier day |
| **⇄ Taken from a colleague** | a colleague had already replied to the customer, now the ticket is assigned to this agent |
| **Helped a colleague** | they replied, but the ticket is assigned to someone else |
| **Reopened by the customer** | the customer wrote again after the last reply |
| **Bot reply approved** | only the bot had written to the customer, and the agent approved it |

Ticking an agent in the bar takes you back to Activity, on the same period.

## ⏰ Waiting customers

*Open tickets where the customer is waiting for a reply, sorted by waiting time.* This is the page for the morning.

**Tiles**: **Stalled for over 2 days**, **Waiting customers**, **Longest wait**, **Overdue** (with those due within 3 days).

**Who has waiting customers** puts first those with the most stalled tickets. Click a name to see only theirs, click again to go back. The colors tell how long the customers have been waiting: up to 1 day, 1 to 2 days, over 2 days.

**Ticket list**

| Column | Meaning |
|---|---|
| **Waiting for** | working days since the first customer message left without a reply |
| **Ticket** | subject and number, with a link to Freshdesk. Below, when it applies: high or urgent priority, **Never answered**, **To be checked** |
| **Agent** | who has it now |
| **Due date** | the one set in Freshdesk: **Overdue**, **Due soon** (within 3 days) or **On time** |
| **Reminders** | how many more messages the customer has sent while waiting |
| **Last internal note** | who left a note after the customer's message, and when. They may have already spoken by phone |

Filters: **Include unassigned**, due date, subject or number. Click a column title to sort. On a phone the main details are under the subject.

How the wait is counted:

- in **working days**, according to the [Calendar](#-calendar): nights count, days off and public holidays do not
- **reminders do not restart it**, and an internal note does not end it
- if the ticket was pending or closed, it starts from the message that reopened it

Not in the list: tickets that are pending or waiting on a third party, those assigned to a bot, and those you opened by writing to the customer, until they reply. Tickets deleted or marked as spam in Freshdesk disappear within about half an hour.

## 📆 Calendar

*Which days are working days.* Averages, typical days and waits are calculated on these days: Monday to Friday, or the days chosen in [Settings](#-settings), without the public holidays chosen there, plus the exceptions made by an administrator.

The page shows a whole year, with the working days of each month. Move the mouse over a day to read why it is or is not a working day, and the note if there is one. A dot marks the days changed by an administrator. If a day is wrong, tell them: only administrators can [change it](#-calendar-exceptions).

## 📤 Export CSV

**Export CSV**, at the top of Activity, downloads the period and the agents you are looking at (everyone, if nobody is selected). It opens in Excel. The button is not there on a phone.

- one row per day, week or month, as in the charts, and a last row with the totals
- one column per agent with the **tickets worked**, then the total, the tickets created and those created and still unassigned

## 🔔 Notices you may see

| Notice | What it means |
|---|---|
| **⚠ Data verified only since…** | from that day the dashboard is sure it has every ticket. Earlier ones may be there, but some may be missing, so totals can be lower than the real ones. An administrator can [import the history](#-importing-history) |
| **⚠** next to a day, week or month in the charts | it starts before the verified data |
| **To be checked** | the messages of that ticket have not been read yet: it may already have a reply |
| **estimated**, in the handovers | worked out from the replies, because changes of assignee were not recorded yet at that time |
| **API quota · slowed down** (yellow) | the requests left for this hour are running low: updates arrive less often |
| **API quota · paused until 11:00** (red) | only the [part to keep free](#-api-quota) is left, so the dashboard has stopped asking. It resumes by itself |
| **Freshdesk changed the API quota…** (administrators, for 3 days) | Freshdesk now allows a different number of requests, or counts them by the minute instead of by the hour. The dashboard adapts by itself: check that the [parts to keep free](#-api-quota) are still right |
| **API quota · limit reached, until 10:21** (red) | Freshdesk is refusing requests: the account has used all those it can make, often because of other integrations. It resumes by itself |
| **There are 320 open tickets, but the Freshdesk search returns 300 at most…** | the list of waiting customers may be incomplete or out of date |
| **Server unreachable** | the dashboard is off, or the network is down |
| A red box at the top | something is wrong with the updates or the configuration: tell an administrator. See [Troubleshooting](#-troubleshooting) |

## 📐 What the numbers mean

Only **messages the customer can read** count: replies and public notes. Internal notes do not.

| Name | Meaning |
|---|---|
| **First touch** | tickets the agent works on for the first time, even if opened days before |
| **Follow-ups** | tickets they had already worked on, on an earlier day |
| **Worked** | first touch + follow-ups. Over several days they add up: a ticket worked on 3 days counts as 3 |
| **Worked per day**, **Per day** | tickets worked divided by the working days |
| **Replies** | messages sent that the customer can read |
| **Bot reply approved** | only the bot had written to the customer, and the agent who has the ticket set it to pending, or resolved or closed it. It is a ticket worked, not a reply, and counts once per ticket |
| **Tickets created** | tickets opened in the period, whoever they are assigned to today |
| **Typical day**, **Usually** | the median of the tickets worked on the last 20 full working days on which the agent replied, looking back 120 days at most. At the top of Activity it is the same thing for all the agents shown, together. Next to **Tickets created** it is the median of the tickets created, only when everyone is shown. It is halved on half days and missing on non-working days, or with fewer than 5 days to work it out from |
| **Open now** | tickets in the Freshdesk status Open (yours may call it something else, e.g. "In lavorazione"), assigned to the agent at this moment, whatever the period |
| **Reopened by the customer** | follow-ups where the customer wrote after the last reply |
| **Taken from a colleague** | a colleague had already replied, now the ticket is theirs |
| **Helped a colleague** | they replied, but the ticket is assigned to someone else |
| **Handovers**, **Passed to colleagues** | changes of assignee from one agent to another. If in between the ticket had no agent, or went through a bot, it is still one handover. It does not necessarily mean a difficult ticket: it can also correct a wrong assignment |
| **Long-running tickets** | tickets that have taken at least 5 different days of work, counted since they were opened and with all agents together |
| **Average** (dotted line) | tickets worked divided by the agents who worked in the period: whoever was away does not lower it |
| **Waiting customers** | open tickets without a reply, or where the customer wrote after the last one |
| **Waiting for**, **Longest wait** | working days since the first message left without a reply |
| **Stalled** | waiting for more than 2 working days |
| **Reminders** | further messages from the customer after the first one left without a reply |
| **Overdue**, **Due soon** | past the due date set in Freshdesk, or within 3 days of it. If nobody has ever replied, the due date of the first reply counts too |

**About averages**

- They count working days only. Work done on days off and public holidays stays in the total.
- If the period starts before the verified data, they count only from that day on.
- "Hours of the day" is different: it divides by how many times that weekday falls in the period, public holidays included.

**About the past**

- Handovers are exact only from the day the dashboard started recording them: the pages tell you which day.
- Bot replies approved in past months are counted on the low side, because Freshdesk does not always give the date.

---

# 🔧 For administrators

## 🚀 First start

To try it on your own computer, follow the [quick start in the README](../README.md#-quick-start). For a team, see [Installing on a server](#-installing-on-a-server). Then:

1. **Sign in as `admin`** with the temporary password shown in the server console (or the one in `ADMIN_PASSWORD`, if you set it), and choose your own. Until you do, every restart generates a new one: if you lose it, just restart (on a server: `docker compose restart app`).
2. In **Settings**, in the top-right menu, **check the time zone** before anything else. The page suggests the one of your browser: if you need another one, choose it from the list. Without a choice it is that of Rome. It decides which day each message belongs to, and **it can no longer be changed once tickets have been downloaded**.
3. **[Connect Freshdesk](#-connecting-freshdesk)**, on the same page. The first update starts as soon as you save.
4. **[Exclude the bots](#-bots)**, if an account replies automatically.
5. **[Import the history](#-importing-history)**: without it, the data starts from the day of the first update.
6. **Choose working days, public holidays and working hours** in Settings, if yours are not Monday to Friday, the Italian ones and 7 to 20, and add the closures of your company to the **[Calendar](#-calendar-exceptions)**.
7. **[Add the users](#-users-and-roles)** and **[save the groups](#-managing-groups)**. First read [which personal data they will see](#-personal-data).

> [!TIP]
> To use your own name instead of `admin`: create yourself as an administrator in **Users**, sign in with that name and delete `admin`.

## 🌐 Installing on a server

You need:

- a 64-bit Linux server, Intel, AMD or ARM, with an IPv4 address: GitHub and Freshdesk do not answer over IPv6, visitors can use it;
- 1 GB of free disk: the dashboard and the proxy take less than 400 MB, and an update needs the same space again. The database takes less than 1 MB for every 1,000 tickets;
- about 100 MB of free memory for the dashboard when idle;
- `git`, and Docker Engine 27.0.1 or later with Compose: `docker version` shows it. The one packaged by Debian 13 is older and cannot create the network: use [the one from Docker](https://docs.docker.com/engine/install/);
- a public name for the dashboard.

Everything for a server is in the `docker` folder, with its own `.env` and `data`: the `docker compose` commands of this guide are run from there. Three installations are ready:

| Your server | What starts | File |
|---|---|---|
| **has no web server** | the dashboard and nginx, which gets the HTTPS certificate and renews it by itself | `compose.nginx.yaml` |
| **has no web server**, and you prefer Traefik | the dashboard and Traefik, which does the same | `compose.traefik.yaml` |
| **already has a reverse proxy** | only the dashboard | `compose.yaml` |

### 1. The public name and the first start

Work as root or as a user in the `docker` group. Download the project with `git clone`, then from its folder:

```bash
cd docker
install -m 600 .env.example .env   # readable only by you
mkdir -p -m 700 data certificates  # certificates is not needed if you already have a proxy
chown 1000:1000 data               # only if you are root
```

Write the public name in `ALLOWED_HOSTS` in `.env`, without `https://` and without the port. To any other name the page answers only "Invalid host header". Several names, separated by commas, only if you have a proxy of your own.

```ini
ALLOWED_HOSTS=dashboard.mycompany.com
```

Then start it with the file chosen above. Docker downloads the dashboard, already built:

```bash
docker compose -f compose.nginx.yaml up -d
docker compose -f compose.nginx.yaml logs app   # the temporary password of admin, to be changed at the first sign-in
```

- **With nginx or Traefik, write `-f` and the file in every `docker compose` command of this guide**, as here. Without `-f`, Compose uses `compose.yaml`, which has only the dashboard.
- **The `data` folder must belong to the user the dashboard runs as**, which is number 1000. If you are not root, write your own numbers in `APP_UID` and `APP_GID` in `.env`: `id -u` and `id -g` show them.
- **A single instance**, with `data` on a local disk.
- With `compose.yaml` the dashboard listens on `127.0.0.1:8000`. For another port set `PORT` in `.env`, and write it in the `proxy_pass` of your proxy too.
- **After changing `.env`** run `docker compose up -d`: `docker compose restart` does not read the file again.

### 2. HTTPS and the proxy

**HTTPS is required**: without it signing in is refused, because someone on the network could read the password.

**With `compose.nginx.yaml` or `compose.traefik.yaml`** there is nothing to configure. The certificate comes from Let's Encrypt, whose terms you accept by using it, and arrives after the first start if:

- the public name already points to the server;
- ports 80 and 443 are free, and can be reached from the internet.

The certificate and its private key stay in the `docker/certificates` folder, which only nginx or Traefik can read. There is no need to back it up: if it is missing, a new certificate is requested.

If the name works only inside your network, use your own proxy with your own certificate. The configuration is in `docker/nginx` or `docker/traefik`; after changing it, restart nginx or Traefik, e.g. `docker compose -f compose.nginx.yaml restart nginx`.

**With your own proxy**: the dashboard is published only on `127.0.0.1`, so the proxy must be **on the same server**. With nginx:

```nginx
# outside "server". With IPv6 a visitor is a whole /64 network
map $binary_remote_addr $visitor {
  default $binary_remote_addr;
  "~(?s)^(?<net>.{8})" $net;  # the first 8 bytes: an IPv4 address only has 4
}
limit_req_zone $visitor zone=dashboard:10m rate=20r/s;

# inside "server"
location / {
  limit_req zone=dashboard burst=600 nodelay;
  limit_req_status 429;
  proxy_pass http://127.0.0.1:8000;
  proxy_set_header Host $http_host;   # with $host the port is lost: if it is not 443, signing in is refused
  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

> [!WARNING]
> The proxy must **add** the address of whoever connects to `X-Forwarded-For`, as in the example. The dashboard uses it to stop those who try many passwords. If the proxy forwards the header just as it received it, an attacker can make it up and try without limit; if it is missing, all new browsers share a single limit.

With Traefik, add this to the files it reads (`providers.file`). `websecure` and `letsencrypt` are the names used in your own configuration:

```yaml
http:
  routers:
    support-tide:
      rule: Host(`dashboard.mycompany.com`)
      entryPoints: [websecure]
      middlewares: [support-tide]
      service: support-tide
      tls:
        certResolver: letsencrypt
  middlewares:
    support-tide:
      rateLimit:
        average: 20
        burst: 600
        sourceCriterion:
          ipStrategy:
            ipv6Subnet: 64  # with IPv6 a visitor is a whole /64 network
  services:
    support-tide:
      loadBalancer:
        servers:
          - url: http://127.0.0.1:8000  # with Traefik in a container: http://support-tide-app-1:8000
```

If your Traefik runs in a container, there `127.0.0.1` is the container itself: connect it to the network of the dashboard, which must already be running. In the compose file of Traefik:

```yaml
services:
  traefik:
    networks: [default, support-tide]  # default, or the networks you already have
networks:
  support-tide:
    external: true
    name: support-tide_default
```

Traefik already adds the address by itself, unless `forwardedHeaders.notAppendXForwardedFor` is on.

The dashboard trusts that header only from the network defined in `compose.yaml`. If you change the network there, change `FORWARDED_ALLOW_IPS` too.

**Limit on the requests**: in all these cases the proxy accepts 20 requests per second from each address, with peaks of 600, for the pages and for everything else. Beyond that it answers `429` and the dashboard does not even notice. People in the same office often share one address: this is why the peak is high. Traefik is less strict than nginx: after a pause of a second or two it accepts another 600. With another proxy, set a similar limit there: the dashboard has none of its own. A flood from many addresses at once must be stopped before the server, by the firewall or the provider.

### 3. Choosing the first password (optional)

For automatic deployments, instead of looking for the password in the logs, set it in `ADMIN_PASSWORD` in `.env`. Generate it with `openssl rand -hex 16`.

- At least 15 characters, without spaces and without the word "admin". A symbol is not required; if there are any, put the password in single quotes, and do not use apostrophes inside.
- If it is not valid the dashboard does not start, and `docker compose logs app` says why.
- It must be changed at the first sign-in, because it stays there in clear text. After that the line no longer counts and can be removed.

### 4. Is it working?

`docker compose ps` shows `healthy` next to the container, or `unhealthy` if the dashboard does not answer or cannot read its database. The check runs every 30 seconds and becomes `unhealthy` after 3 failures. It only reports the problem: the reason is in the [log](#-logs).

A monitoring program can use the same address, `/api/health`, without signing in: it answers `200` if all is well and `503` if the database cannot be read. It does not tell whether Freshdesk answers: a red notice on the page does.

## 🔌 Connecting Freshdesk

In **Settings**, enter:

1. **Domain**: for `https://mycompany.freshdesk.com` enter `mycompany`
2. **API key**: in Freshdesk, Profile Settings > API key

Press **Check**, the icon next to the key: it tries domain and key with Freshdesk. Green, they work, and the agents it finds are listed below, so you can already tick the [bots](#-bots). Red, they do not, and the reason is under the field. It saves nothing. With a key already saved, leave the field empty: it says whether that one still works, and reads the agents again.

Then press **Save**: the agents appear in every page and the first update starts right away. A new key or domain is first tried with Freshdesk, together with the other one already saved: the key must be able to read the list of tickets, their replies and the search, and its owner must be able to see **all** the tickets. Otherwise nothing is saved, and the reason is in the bar with the button. **Check** tries the same things. To change other settings later, leave the key empty: the saved one stays.

In Freshdesk an agent can be limited to the tickets of their groups, or to their own. With the key of such an agent the numbers would look complete but be too low: it is refused. If the permission changes later, or the key is in `.env`, the updates stop and a red notice says so. Once the key is right they start again from the last check that went well, so nothing is missing.

If later the key can no longer read the replies, a red notice on the page says so. The tickets stay in the queue, and their replies are downloaded as soon as the key can read them again, or you enter another one.

- 🔒 **It only reads.** Any request to Freshdesk other than a read is blocked before it leaves.
- 👑 **Whose key?** Best that of a Freshdesk administrator: only they can read the full list of agents. With another key the names are searched by the email domain of the key's owner; if some are still shown as "Agent 123", add **Terms to search for agents** in Settings.
- 🔑 **The key is stored encrypted** and never shown. The secret that opens it is in a separate file, `data/support-tide.db.key`: a copy of the database alone does not reveal the key, a copy of the whole `data/` folder does. If someone may have copied that folder, generate a new key in Freshdesk: replacing it only here is not enough.

## 🧩 Settings

In the top-right menu, only for administrators. On a wide screen the column on the left shows which part of the page you are in, and a click goes to another one.

As soon as you change something, a bar at the bottom says how many changes there are to save: **Save** applies them immediately, without a restart, and **Discard changes** goes back. If you leave the page before saving, sign out, change the language or reload, it asks you to confirm. An import already running finishes with the previous settings.

Next to every name there is an **ⓘ**: it explains the entry better and says its name in the `.env` file. **Quota to keep free** has its own part, with a drawing of a working day: it changes with the numbers, and shows how much of the quota the dashboard can use hour by hour. At the end of the page is what cannot be changed there: the domain and the time zone once tickets have been downloaded, and the entries that are only in `.env`.

| Setting | What it does | Default and limits |
|---|---|---|
| **Domain**<br>`FRESHDESK_DOMAIN` | which Freshdesk to read. Locked after the first ticket | the full address works too |
| **API key**<br>`FRESHDESK_API_KEY` | used only to read. The page says only whether there is one. **Check** tries it without saving, and a new one is saved only if it can read the tickets and their replies | up to 200 characters |
| **Address for ticket links**<br>`TICKET_BASE_URL` | only if your helpdesk has its own domain, e.g. `helpdesk.mycompany.com`. `https://` is added if it is missing | empty = the Freshdesk one |
| **Accounts that reply automatically**<br>`BOT_AGENT_IDS` | the [bots](#-bots) to exclude, ticked by name. **Refresh agents** reads the list again, e.g. for a new colleague: by itself it happens every hour | none. The names appear after **Check** or the first update |
| **Terms to search for agents**<br>`AGENT_SEARCH_TERMS` | parts of names or emails, separated by commas, to find agents still shown as "Agent 123" | empty. At least 2 letters each |
| **Time between updates**<br>`SYNC_SECONDS` | how often to ask Freshdesk for news, in seconds | 60. From 30 to 3600 |
| **Maximum number of requests**<br>`MAX_REQUESTS_PER_MINUTE` | per minute: leaves room for other integrations. During an import, the import and the updates share it | 120. From 1 to 1000 |
| **Working hours**<br>`WORK_HOURS` | when the other integrations are in use. For the two parts to keep free, and for the [nightly check](#the-nightly-check), which is done outside these hours. Averages and waits count whole days | 7 to 20. In `.env`: `7-20`, `0-24` = always open, `22-6` = until the next morning, which belongs to the day the shift starts |
| **During working hours**<br>`QUOTA_RESERVE_PERCENT` | the part of the [API quota](#-api-quota) to keep free: the dashboard does not touch it, updates and imports alike | 40%. From 0 to 90 |
| **Outside working hours**<br>`QUOTA_RESERVE_OFF_HOURS` | the same, outside the **Working hours** and on non-working days | 10%. From 0 to 90 |
| **Time zone**<br>`TIMEZONE` | decides which day and hour each message belongs to, for everyone who looks. Locked after the first ticket | all of them, by area and city, with the difference from Greenwich as of today. On a new installation the page suggests that of your browser. Without a choice, Rome. In `.env`: the technical name, such as `America/New_York` or `Europe/Rome` |
| **Working days**<br>`WORKDAYS` | the days of the week you work, from one to all seven. They apply to past periods too | Monday to Friday. In `.env`: `mon,tue,wed,thu,fri` |
| **Public holidays**<br>`HOLIDAYS` | the days closed every year: those of Italy, of the United States (federal), of England and Wales, **Custom** = to [mark by hand](#-calendar-exceptions), or **None**, if you never close for one. They apply to past years too | Italy. In `.env`: `italy`, `us`, `england`, `custom` or `none` |
| **Log detail**<br>`LOG_LEVEL` | `DEBUG`, `INFO` or `WARNING`. `DEBUG` also shows every request | `INFO` |

### Page or `.env`?

What you save on the page wins, then the `.env` file, then the default. The page never modifies `.env`. Under every entry saved on the page, **Restore** goes back to the value in `.env` or to the default, and shows which one it is.

> [!NOTE]
> If you change an entry in `.env` and nothing happens, it has probably been saved on the page: restore it there. Changes to `.env` need a restart: on a server `docker compose up -d`, because `docker compose restart` does not read the file again.

On a server the file is `docker/.env`: it can hold the entries of the table above too.

These can only be changed in `.env`, with a restart. The page shows the first two:

| Entry | What it does |
|---|---|
| `DB_PATH` | where the database is. Default `data/support-tide.db`, inside the project folder. On a server it must stay in `data/`, the only folder that is kept |
| `ALLOWED_HOSTS` | the names that open the dashboard, besides `localhost` and `127.0.0.1` |
| `ADMIN_PASSWORD` | the password for the very first sign-in, see [above](#3-choosing-the-first-password-optional) |

**Domain and time zone are locked** after the first ticket downloaded: two accounts, or two ways of counting days, would mix. To change them, start with another database (`DB_PATH`). Do not change them in `.env` either: the lock only covers the page.

## 🙋 Users and roles

Users sign in to the dashboard: they are not the Freshdesk agents. Everyone sees the same data; the role decides who can make changes.

| Role | What they can do |
|---|---|
| **Administrator** | everything: groups, Calendar, Settings, history import and users |
| **Read-only** | look and export, and manage their own password, 2FA and language |

In **Users**, in the top-right menu:

- **Add a user**: name and role; the ⓘ next to **Role** says what each one can do. The temporary password is shown only once: pass it on in person or through a secure channel. It is changed at the first sign-in.
- **Role**: change it from the list, at any time.
- 🔑 **Reset the password** (the key): gives a new temporary one, and whoever was signed in with the old one is signed out.
- 🛡️ **Turn off 2FA** (the crossed-out shield, only if they use it): for those who lost both phone and recovery codes. The password stays the same.
- 🗑️ **Delete** (the bin): they can no longer sign in. Data and groups stay.

The name of each icon appears when the mouse is over it, and nothing happens until you confirm. You cannot do these things to your own user, so there is always an administrator left.

## 📋 Managing groups

Groups are the same for all users and are saved only in the dashboard.

- **Create**: tick up to 8 agents in the bar, then **Save selection** and give it a name.
- **Edit** (the pencil): change its name, and tick or untick its agents in the list below, from 1 to 8. Until you save or cancel, that list shows the agents of the group, with ticks of a single color. The numbers on the page do not change, and then the list shows again the agents you had selected.
- **Delete** (the bin): only the group goes away, not its agents.

The two icons appear when the mouse is over the group, and are always visible on touch screens.

If someone in the group is no longer among the agents, for example an account now marked as one of the [bots](#-bots), Edit says so. When you save, only the agents ticked stay in the group.

## 🎉 Calendar exceptions

Click a day in the [Calendar](#-calendar) and choose:

| Choice | It counts as |
|---|---|
| **Working day** | 1 |
| **Half day** | 0.5 |
| **Closed** | 0 |

You can add a note, e.g. "morning only". **Restore the default** removes the exception.

- Use it for company closures, for the feast of your patron saint, and for every public holiday if [Settings](#-settings) says **Custom**. An exception is for one day of one year: mark it again the next year.
- The dates of the public holidays in the lists are calculated for every year, Easter included. In the United States and in England those on a weekend also close the day they move to. If a law adds one, or one is proclaimed for a single year, mark it here.
- Past days can be corrected too: averages, typical days and waits update immediately.
- It applies to everyone: the days off of a single agent cannot be entered.

## 📥 Importing history

Without an import, the data starts from midnight of the first day. An import adds the previous months, and with them the comparisons and the typical days.

### From the page

1. **Import history**, in the top-right menu, or in the "Data verified only since…" notice.
2. Choose only the day to start from: the end is automatic, up to the data already verified.
3. Follow the progress: first the ticket list, then the replies. You can close the window; to open it again, click **Importing history…** at the top right, or in the user menu on a narrow screen. The updates go on meanwhile: the time under the name keeps moving.

**Stop** saves what was downloaded. With **the same date**, **Resume** picks up where it left off. The import also stops and saves if the dashboard is turned off.

### From the terminal

```bash
./run.sh --backfill 2026-12-01    # with the dashboard off, or already running
```

- With the dashboard off, it starts it and then imports.
- With the dashboard running, it asks it for the import and shows the progress: Ctrl+C stops the import, closing the terminal does not. An administrator must have already chosen their password.
- In the Dev Container, put `dc` in front. With Docker on a server, use the page.

> [!NOTE]
> The history is complete for about the last 4 months: Freshdesk archives tickets closed and inactive for 120 days, and no longer lists them. The page does not let you go further back. The terminal does, but those days stay "not verified".

An import can take a long time and uses the API quota. In the evening, at night and on non-working days it can go faster, because it may use more of it.

### The nightly check

Once a day, outside the **Working hours** of the Settings, the dashboard compares the tickets of the last two weeks with Freshdesk. The updates should never lose anything: this is a second look.

- It finds the tickets that are missing, those saved in an older version, and those without the last message of the agent or of the customer.
- It reads only those again, and **corrects their numbers for the past days too**. The others are not read again.
- It needs 2 requests for every 100 tickets, plus one for every ticket to read again.
- The result is in the [log](#-logs): "Nightly check: 640 tickets of the last 14 days compared, 0 read again, 0 missing replies found". A ticket merged into another one can be read again every night: its replies are in the other one, so none is found.
- It does not see everything: a message missing in the middle, with others after it, and in a few tickets the last one, come back only when the ticket is updated again, because then all its messages are read.
- If the right moment does not come for two days, for example because the computer is off at night, the check is done anyway.

## 🔋 API quota

Freshdesk allows a certain number of requests per hour, **shared with all your other integrations**. The ring in the top bar shows how many are left; move the mouse over it for the details. **The notch on the ring is where the updates stop**: at 40% in working hours, at 10% outside them, if you have not changed the two values.

| Color | Status |
|---|---|
| 🔵 blue | normal |
| 🟡 yellow | **close to the notch**: less than a quarter of the usable part is left, whoever has used the rest: the updates, an import or your other integrations. With **slowed down**, the updates are also spacing out their requests |
| 🔴 red | **at the notch**: only the part to keep free is left. The updates are **paused**, and resume by themselves in the next hour |
| 🔴 red | **limit reached**: Freshdesk refused a request, of the updates or of an import, because the whole account made too many. It resumes by itself at the time shown |

- What uses it: at least one request per update (one for every 100 changed tickets), one for every ticket whose replies must be read, a few every half hour to check the open tickets, and a few once a day for the [nightly check](#the-nightly-check). In an import, the ticket list costs twice as much.
- The part to keep free is chosen in the Settings, and applies in the same way to the updates every minute and to an import. It is 40% if not changed. With a low value your other integrations may find no requests left. With 0 the updates stop only when the quota is finished.
- An import stops a little before, and leaves another 10% of the quota to the updates: while it waits for the next hour, today's data keeps arriving. Meanwhile the updates read only the tickets changed today; the import reads the others.
- Outside the **Working hours** of the Settings, and on non-working days, there is a second value, 10% if not changed. If it is lower than the first, the dashboard gets there little by little during the hour, so that the requests last: from 40% at the start to 10% after 45 minutes. Below that moving value the updates only slow down; they stop at the second value, where the notch is. The text of the ring shows both.
- If Freshdesk changes the limit, for example from hours to minutes, the dashboard reads it from the answers and adapts; administrators see a notice. The same goes for the lower limits some requests can have.
- To use less, raise **Time between updates** or the two parts to keep free.

## 🤖 Bots

If an account replies automatically, it would look like an agent with a lot of work. Tick it in **Settings** → **Accounts that reply automatically**:

- it disappears from numbers and lists, in the history already imported too
- the tickets assigned to it disappear as well, and never appear in Waiting customers. Among the tickets created they count only if an agent has replied too
- the work of the agents always counts, even on a ticket that then goes to the bot
- when an agent approves the bot's reply, it counts as a ticket worked: **Bot reply approved**

## 🔏 Personal data

The dashboard shows how much each person works, by name. Before giving it to a team, know what it keeps and who sees it.

| Whose | What is saved in `data/` |
|---|---|
| **Your agents** | name, email address, and when they replied to each ticket, wrote a public note, received it or passed it on |
| **Your customers** | the subject of the tickets, which may contain a name, and when they wrote. **Not** their names, their addresses or the text of the messages |
| **Users of the dashboard** | user name, role, language, last sign-in. Passwords only as a hash. The [log](#-logs) also holds who signed in or got a password wrong and from which network address, and what administrators change |

- **Who sees it**: every user sees everything about agents and tickets. There is no role that shows only one's own numbers. Users and log are for administrators.
- **Where it goes**: nowhere. The dashboard talks only to your Freshdesk, and only to read.
- **How long it stays**: until you delete the database. Old tickets are not removed by age, and one deleted from Freshdesk leaves "Waiting customers" but its subject and its dates stay here. To start again, stop the dashboard, move the database away and [import](#-importing-history) only the period you need: users, groups, calendar and settings must be entered again.

> [!IMPORTANT]
> Numbers on the work of single people are personal data, and in many workplaces there are rules on measuring them: telling the people concerned first, or an agreement with their representatives. Whoever installs the dashboard must check which ones apply to them. This page is not legal advice.

## 💾 Backup and moving to another computer

Everything is in the `data/` folder (`docker/data/` on a server, `data-dev/` in the Dev Container):

| File | What it holds |
|---|---|
| `support-tide.db` | tickets, groups, calendar, settings, users |
| `support-tide.db.key` | the secret that opens the API key saved from the page |
| `totp.key` | the secret for the 2FA codes. It exists once someone has turned 2FA on |
| `support-tide.log` | the [logs](#-logs) |
| `backfill.json`, `backfill.lock` | progress of the import: not needed in a backup |

**To make a backup**, stop the dashboard and copy `support-tide.db`. On a server: `docker compose stop app`, copy it from `docker/data`, then `docker compose start app`. If there is a `support-tide.db-wal` next to it, copy that too: it holds the latest changes.

> [!WARNING]
> Keep the two `.key` files in a different place from the copies of the database: whoever has both can read the API key and calculate the 2FA codes.

If you restore the database without them, nothing else is lost: enter the API key again in Settings (until then the one in `.env` is used, if there is one). Those who have 2FA sign in with a recovery code, or an administrator turns it off for them.

On a server the files must belong to the user of the dashboard. If you copied them back as root, from the `docker` folder: `chown -R 1000:1000 data`, or your `APP_UID` and `APP_GID`.

**To move to another computer**

1. Stop the dashboard on the old one.
2. Get the project on the new one, and copy there `.env`, if you have one, and the `data/` folder: on a server they are `docker/.env` and `docker/data`. Do not copy `.venv`.
3. Start it. Whatever is missing from the days in between is downloaded by itself.

`.env` and `data/` contain the API key and confidential data: do not send them by email or chat. The two copies do not sync with each other, and two dashboards must never use the same database.

## 🆘 Lost passwords and phones

The sign-in page cannot recover anything by itself, and no email is sent: an administrator does it, after making sure that the request really comes from that person.

| What was lost | What to do |
|---|---|
| The password | in **Users**, an administrator presses **Reset the password** and passes on the temporary one, shown only once. The user chooses their own at the next sign-in. 2FA stays on |
| The phone, but not the recovery codes | nobody else is needed: sign in with a recovery code, then **My account** → **Turn off 2FA**, which asks for the password and one more code |
| Phone and recovery codes | in **Users**, an administrator presses **Turn off 2FA**. The password stays the same, and is enough to sign in |
| Password, phone and recovery codes | in **Users**, both |
| Any of these, for the **only administrator** | [the command below](#the-only-administrator). With a recovery code left, a lost phone does not need it |
| The temporary password of `admin`, before ever choosing one | restart (on a server: `docker compose restart app`): the console shows a new one |

### The only administrator

With the name of the user, here `admin`:

```bash
./run.sh --admin "admin"                                  # on your computer
dc ./run.sh --admin "admin"                               # in the Dev Container, from outside it
docker compose exec app python -m scripts.admin "admin"   # on a server, from the docker folder
```

- **If the user exists**, it asks for a new password, turns off 2FA and signs out whoever was using that account. **If not**, it creates a new administrator: check the name it shows before typing the password, and stop with Ctrl+C if it is wrong.
- It works with the dashboard running, and touches neither data nor settings.
- The password follows [the usual rules](#-signing-in): for `admin` it cannot contain "admin". Type it just as it is: symbols need no quotes and no `\`. For a lost phone it can be the one you already had.
- An `admin` that never got its own password is deleted, if you give another name.

> [!WARNING]
> Do not use it for a read-only user: it would make them an administrator. Use **Users**.

## 🔄 Updating

Make a [backup](#-backup-and-moving-to-another-computer) and read what has changed on the [releases page](https://github.com/francio87/support-tide/releases). Then:

| Where | Commands |
|---|---|
| On your computer | stop with Ctrl+C, `git pull`, `./run.sh` |
| On a server | see below |
| In the Dev Container | `git pull`, `dc stop && dc up` |

On a server, from the `docker` folder:

```bash
git pull
docker compose -f compose.nginx.yaml pull            # the latest dashboard and nginx
docker compose -f compose.nginx.yaml up -d
docker compose -f compose.nginx.yaml restart nginx   # reads its configuration again
```

With Traefik write `traefik` in place of `nginx`. With `compose.yaml` you only need `git pull`, `docker compose pull` and `docker compose up -d`. Every update leaves the previous image on the disk: `docker image prune` removes the old ones.

On your computer and in the Dev Container, `git pull` also brings the changes not released yet: they are at the top of the [CHANGELOG](../CHANGELOG.md). `./run.sh` installs the dependencies and builds the interface again by itself when needed.

Pages left open reload by themselves in about a minute, as soon as nobody is typing in them.

### Staying on a version, or going back

On a server, `latest` in the compose file is the newest version. To stay on another one, write its number in place of `latest`, for example `ghcr.io/francio87/support-tide:0.5.0`, then run `docker compose up -d`.

> [!WARNING]
> An earlier version may not work with the database of a newer one. To go back, stop the dashboard and delete `support-tide.db-wal` and `support-tide.db-shm` from `docker/data`, if they are there. Then put back the [backup](#-backup-and-moving-to-another-computer) made before the update, and start the earlier version.

### Trying the changes not released yet

On a server, write `ghcr.io/francio87/support-tide-preview:main` in the compose file, in place of `ghcr.io/francio87/support-tide:latest`. Then update as usual. This image is made again at every change that enters the project, after the automatic checks. What has changed is at the top of the [CHANGELOG](../CHANGELOG.md).

The page shows which image it is after the version, at the top left: `0.5.1 main 827acdf` has the changes made after 0.5.1, up to commit `827acdf`. On a phone it is in the top-right menu. To try a single pull request, write its number in place of `main`, for example `pr-31`.

- **Make a [backup](#-backup-and-moving-to-another-computer) before every update**: the released version may not work with a database used by a newer one.
- These images are deleted after 30 days. If the download fails, the dashboard you have keeps working: update again after the next change to the project.

### Building the image yourself

This is only for those who change the code. It needs 1 GB of free memory and 2 GB of free disk. From the main folder of the project:

```bash
docker build -t support-tide .
```

In the compose file write `image: support-tide` in place of `image: ghcr.io/francio87/support-tide:latest`. Then, from the `docker` folder, run `docker compose up -d`. At every update build it again, and download only the proxy: `docker compose -f compose.nginx.yaml pull nginx`. If other people use your version, you must offer them its source code: see the [license](../README.md#-license).

## 📜 Logs

- `data/support-tide.log`: everything the server does, with times in your time zone. Older parts are in `.log.1`, `.log.2` and `.log.3`, of about 2 MB each.
- The console shows the same messages, plus the first temporary password and the reason if the dashboard does not start, which are never written in the file. With Docker: `docker compose logs app`. In the Dev Container: `data-dev/startup.log`, and the other logs are in that folder too.
- For more detail, set **Log detail** to `DEBUG` in Settings.

## 🩺 Troubleshooting

### Opening and signing in

| Message or symptom | What to do |
|---|---|
| "Invalid host header" | write the name in `ALLOWED_HOSTS` in `docker/.env`, without `https://` and without the port, then `docker compose up -d`. With nginx or Traefik add `-f`, as [here](#1-the-public-name-and-the-first-start) |
| "Signing in requires HTTPS…" | open the page with `https://`. If there is no HTTPS yet, see [HTTPS and the proxy](#2-https-and-the-proxy) |
| "Origin not allowed" | the proxy changes the `Host` header, or loses the port: see the [nginx example](#2-https-and-the-proxy) |
| "Wrong user name or password. At the first sign-in the user name is admin…" | nobody has chosen a password yet: look for the last one in the console, or restart to get a new one |
| Password or phone lost, also by the only administrator | see [Lost passwords and phones](#-lost-passwords-and-phones) |
| "Too many wrong attempts…" for people who made no mistakes | from a new browser the limit is shared by everyone with the same network address: wait 15 minutes. If it happens to people in different places, the proxy is not adding the address to `X-Forwarded-For` |
| "ADMIN_PASSWORD is not valid" in the log, and it does not start | choose one that follows [the rules](#3-choosing-the-first-password-optional), or leave it empty |
| "Cannot write to /srv/data…" in `docker compose logs app`, and it does not start | the `data` folder and its files must belong to the user in `APP_UID` and `APP_GID`. If you did not change them: `chown -R 1000:1000 data` |
| "address already in use" or "port is already allocated" when it starts | another program uses port 80 or 443: `ss -ltnp` shows which one. If it is a web server you need, use `compose.yaml` and [your own proxy](#2-https-and-the-proxy). With `compose.yaml` the port is 8000: change `PORT` in `.env` |
| "Pool overlaps with other one on this address space" when it starts | the network 172.31.250.0/24 is already used on the server: change it in the compose file, both in `FORWARDED_ALLOW_IPS` and in `subnet` |
| With `compose.nginx.yaml` or `compose.traefik.yaml` the page does not open with `https://` | the certificate has not arrived: check that the name points to the server and that ports 80 and 443 can be reached from the internet. The reason is in `docker compose -f compose.nginx.yaml logs nginx`. Then `docker compose -f compose.nginx.yaml restart nginx` tries again. With Traefik, write `traefik` in place of `nginx` |
| With `compose.traefik.yaml` the page says "404 page not found" | the address is not the name in `ALLOWED_HOSTS` |
| "required variable ALLOWED_HOSTS is missing a value" | write the public name in `ALLOWED_HOSTS` in `docker/.env` |
| "Cannot read IPv6 setup for bridge…" when it starts | the server starts with `ipv6.disable=1`, and Docker cannot create the network. Remove that boot option: to keep IPv6 off, use `net.ipv6.conf.all.disable_ipv6=1` in `sysctl`, which works |
| The container is `unhealthy` | the dashboard does not answer or cannot read the database: the reason is in `docker compose logs app` |
| "Port 8000 is already in use" | the dashboard is probably already running. For another port: `PORT=8001 ./run.sh` |
| "npm is missing, the interface cannot be built" | install Node 26 LTS, or use the container |
| "the interface was not built" | the reason is just above the message. The packages have already been installed twice: if it is about the network or a missing package, start again later |
| "Page not loaded…", also in place of a chart | reload: the dashboard has probably just been updated |

### Data and Freshdesk

| Message or symptom | What to do |
|---|---|
| "Freshdesk not configured" | enter domain and API key in Settings |
| "Freshdesk rejects the API key" | check key and domain in Settings. A key just entered was not saved |
| "The owner of this API key cannot see all the tickets…" | in Freshdesk that agent has Group Access or Restricted Access to the tickets: use the key of someone with Global Access. A key just entered was not saved |
| "Freshdesk does not let this API key read tickets and replies…" | the key is right, but its owner has too few permissions in Freshdesk: use the key of an administrator. A key just entered was not saved |
| "Enter the Freshdesk domain too…" | the key can only be tried together with the domain. Nothing was saved |
| "There is no Freshdesk with this domain" | write only the name before `.freshdesk.com`. Nothing was saved |
| "Freshdesk does not answer as expected…" while saving domain or key | nothing was saved: try again shortly. If it goes on, check that the server can reach the internet |
| "No agent found with the search…" | the key is not of an administrator and the search found nobody: add search terms in Settings |
| "Last update failed" | it tries again by itself at the next one. Administrators also see the reason. If it goes on, look in the log |
| "The API key saved from the page cannot be read" in the log | `support-tide.db.key` is missing or is another one: enter the key again |
| "3 agents without a name (id …)" | use the key of a Freshdesk administrator, or add search terms in Settings |
| An agent does a huge number of tickets, day and night | it may be an automatic account: see [Bots](#-bots) |
| "API quota · paused until…" often | other integrations are using the quota: see [API quota](#-api-quota) |
| "There are 320 open tickets, but the Freshdesk search returns 300 at most…" | close old tickets in Freshdesk: beyond 300, deleted and spam ones stay in the list |
| The numbers of past months look low | [import the history](#-importing-history). Beyond about 4 months they cannot be completed |
| The averages look wrong | check public holidays and closures in the [Calendar](#-calendar-exceptions) |
| Ticket links open the wrong address | set **Address for ticket links** |
| "It can no longer be changed: tickets have already been downloaded…" | see [domain and time zone](#page-or-env) |

### Import

| Message or symptom | What to do |
|---|---|
| "An import is already running" | only one at a time: follow it from **Importing history…**, at the top right or in the user menu |
| "It cannot be stopped from here…" | it was started in a terminal, or the app has restarted since. Stop it with Ctrl+C in that terminal, or restart the container |
| "History import … stopped by an error" | open **Import history** and press **Resume** |
| "Waiting for Freshdesk quota until…" | nothing: it resumes by itself |
| "The data is already verified from…" | those days are already complete: choose an earlier one |
| "No administrator has chosen a password yet", in the terminal | sign in from the page as `admin` and choose a password, then try again |
