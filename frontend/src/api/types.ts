// Contract with the backend: each type is the reply of an /api endpoint.
// Dates "YYYY-MM-DD" in the configured time zone; instants in ISO 8601. The server sends codes and numbers, never sentences: the texts are in i18n/.

/** taken = first touch, old = follow-ups, worked = the sum of the two, replies = replies sent */
export type Metric = 'taken' | 'old' | 'worked' | 'replies'
export type Granularity = 'day' | 'week' | 'month'

/** GET /api/me · POST /api/login {name, password, code?}, which without a code may answer {code_required: true} · PUT /api/me/password {current, new} ·
    PUT /api/me/language {language}: 204 · POST /api/logout
    GET /api/users · PUT /api/users/{id} {admin} · DELETE /api/users/{id} · DELETE /api/users/{id}/totp */
export interface User { id: number; name: string; admin: boolean
  /** temporary password: until it is changed the other APIs answer 403 */
  must_change: boolean
  /** 2FA on, and how many recovery codes are left */
  totp: boolean; recovery_codes: number
  /** null = never chosen: English */
  language: string | null
  created_at: string; last_login_at: string | null }
/** POST /api/users {name, admin} · POST /api/users/{id}/password: the temporary password, only in this reply */
export interface NewPassword extends User { password: string }

/** POST /api/me/totp {password}: key to confirm with PUT {code}, which returns {recovery_codes} · POST /api/me/totp/disable {password, code} */
export interface TotpKey { secret: string; uri: string }

/** GET /api/agents (bots excluded) */
export interface Agent { id: number; name: string; email: string | null; active: number
  /** open and assigned right now, without the ones pending or waiting on third parties */
  open_tickets: number }

/** GET /api/groups · POST {name, ids} · PUT /{id} {name?, ids?} · DELETE /{id} */
export interface Group { id: number; name: string; ids: number[] }

export interface ApiQuota {
  total: number; remaining: number; reserve_percent: number
  reserve: number   // outside working hours it goes down little by little to `stop`: until then the updates only slow down
  stop: number      // requests left when the updates stop
  paused_until: string | null; slow_interval: number | null; window_end: string | null
  refused?: boolean // paused because Freshdesk refused a request (429), not to keep the reserve
  observed_at: string | null; stale?: boolean
  window_seconds?: number | null // 3600, or 60 with a limit per minute
  changed?: { total: number; window_seconds: number; at: string } // the previous limit, and since when it no longer applies
  /** the import has its own: it stops before the updates */
  import: { paused_until: string | null; refused?: boolean; slow_interval: number | null; sync_part?: number } | null
}

/** History import, running or the last one · POST /api/backfill {from} · DELETE /api/backfill */
export interface Backfill {
  running: boolean
  own: boolean      // started by this server: the only one that can be stopped
  stopping: boolean
  from: string | null
  step: 0 | 1 | 2   // starting, ticket list, replies
  done: number | null; total: number | null // tickets so far; Freshdesk gives no total for the list
  day: string | null           // last update of the ticket reached: they come in this order
  seconds_left: number | null
  outcome: 'done' | 'stopped' | 'error' | null // null = running
  /** checked and verified only when done */
  result: { checked: number | null; tickets: number; replies: number; verified: string | null } | null
  error: string | null // technical detail, in English
}

/** GET /api/status */
export interface Status {
  version: string
  configured: boolean; syncing: boolean
  last_sync_at: string | null; last_sync_ok: boolean
  /** Technical detail, in English. Only administrators get it: for the others it is empty, or "Freshdesk 401" if the key was refused. null = no error */
  last_error: string | null
  agents_error: string | null // as above, but always null for the others
  agents_without_name: number[]
  timezone: string
  complete_since: string | null
  conversations_backlog: number
  api_quota: ApiQuota | null
  backfill: Backfill | null
  backfill_earliest: string // first day an import can complete
}

export interface HourSeries { hourly: number[]; cumulative: number[]; total: number }

/** GET /api/today?date=&agents=1,2 · with agents, everything counts only them · date missing = today; for past days current_hour = 23 */
export interface Today {
  date: string; current_hour: number
  taken: HourSeries; old: HourSeries
  /** first touches of each agent asked for; agents missing = of all those who worked that day. All zeros for whoever has none. */
  series: (HourSeries & { agent_id: number })[]
  created: HourSeries
  unassigned: { total: number }
  /** typical full day of the agents together, null with fewer than 5 days; with agents `created` is always null */
  typical: { worked: number | null; created: number | null }
}

/** GET /api/work?from=&to=&granularity=&agents= · agents missing = everyone */
export interface WorkCounts {
  new: number            // of which:
  from_colleague: number //   taken from a colleague
  support: number        //   helped a colleague
  old: number            // of which:
  reopened: number       //   reopened by the customer
  worked: number         // new + old
  replies: number
}
export interface WorkSeries { new: number[]; old: number[]; replies: number[] } // one value per period
export interface WorkAgent extends WorkCounts {
  agent_id: number; name: string
  by_period: WorkSeries
  /** median of tickets worked over the 20 full active working days before `to`; null with fewer than 5 */
  typical: number | null
  colleagues: { agent_id: number; name: string; taken: number; support: number }[]
}
export interface Work {
  from: string; to: string; granularity: Granularity
  days: number; workdays: number
  periods: string[] // first day of each
  agents: WorkAgent[]                    // sorted by tickets worked, only those with activity
  total: WorkCounts & { by_period: WorkSeries }
  /** typical day by agent id, also for those with no activity in the period */
  typical: Record<string, number>
  /** for the daily averages: from the first day with verified data, with the tickets each agent worked from there on */
  average: { from: string; workdays: number; worked: Record<string, number> }
}

/** GET /api/work/tickets?agent=&from=&to= · one row per ticket and day */
export interface WorkTicket {
  day: string; ticket_id: number; url: string; subject: string
  kind: 'new' | 'old'
  tag: 'from_colleague' | 'support' | null
  colleague_name: string | null
  created_at: string
  age_days: number       // calendar days between opening and the day of work (at first touch: time in the queue)
  replies: number        // 0 = only approved the bot's reply
  reopened: boolean
  status: number | null // null = deleted or spam; names in i18n
}
export interface WorkTickets { from: string; to: string; agent_id: number; name: string; tickets: WorkTicket[] }

/** GET /api/work/long?from=&to=&agents= · agents missing = everyone; longest first, with the days counted since the ticket exists */
export interface LongTickets {
  from: string; to: string
  min_days: number // working days from which a ticket is long-running
  tickets: { ticket_id: number; url: string; subject: string; days: number; status: number | null
    agents: { agent_id: number; name: string; days: number }[] }[]
}

/** GET /api/handovers?from=&to= */
export interface Handovers {
  from: string; to: string
  /** since when changes of assignee are recorded; before that they are estimated from the replies */
  recorded_since: string
  receivers: { agent_id: number; name: string; total: number; from: { agent_id: number; name: string; n: number }[] }[]
  tickets: { ticket_id: number; url: string; subject: string; day: string
    from_id: number; from_name: string; to_id: number; to_name: string; estimated: boolean }[]
}

/** GET /api/heatmap?from=&to=&metric=taken|old|worked|replies|created&agents= · agents missing = everyone */
export interface Heatmap {
  from: string; to: string; metric: Metric | 'created'
  weekday_days: number[] // how many Mondays, Tuesdays, ... in the range
  values: number[][]     // [day 0=Monday][hour 0-23], totals
  average: Pick<Heatmap, 'weekday_days' | 'values'> // what averages are based on: verified data only
}

/** GET /api/global?from=&to=&granularity=&metric=&agents= · agents missing = everyone; created counts the current assignee */
export interface PeriodSeries { values: number[]; total: number; daily_avg?: number | null } // the average only counts verified data
export interface Global {
  from: string; to: string; granularity: Granularity; metric: Metric
  days: number; workdays: number; periods: string[]
  all: PeriodSeries; daily_avg: number | null
  created: PeriodSeries; unassigned: PeriodSeries
}
// GET /api/export.csv takes the same parameters, plus agents=

/** GET /api/waiting · open tickets where the customer had the last word */
export interface WaitingTicket {
  id: number; url: string; subject: string
  agent_id: number | null; agent_name: string | null // null = unassigned
  priority: number
  created_at: string
  waiting_since: string  // first customer message left without a reply, or the one that reopened the ticket
  waiting_days: number   // in working days, with decimals
  reminders: number      // further customer messages after the first unanswered one
  never_answered: boolean
  uncertain: boolean     // messages not read yet: "to be checked"
  due_by: string | null  // the nearest applicable deadline
  due_state: 'overdue' | 'soon' | 'ok' | null // soon = within 3 days
  last_note: { agent_name: string; at: string } | null // internal note after the customer's message
}
export interface Waiting {
  refreshed_at: string | null
  over_limit: number | null // open tickets, when they are more than the 300 the Freshdesk search returns: the list may be out of date
  answered_open: number // Open but already answered, so not in the list
  tickets: WaitingTicket[] // oldest first
}

/** GET /api/calendar?year= · PUT /api/calendar/{day} {kind, note} · DELETE /api/calendar/{day} */
export type DayKind = 'work' | 'half' | 'closed'
export interface CalendarDay {
  day: string; workday: boolean; weight: number
  reason: string | null // why it is not a working day by default: a key of `holidays` in i18n
  override: DayKind | null; note: string | null
}
export interface Calendar { year: number; holidays: HolidayList; days: CalendarDay[]; workdays_by_month: number[]; workdays: number }

export type HolidayList = 'italy' | 'us' | 'england' | 'custom' | 'none' // custom = to be marked in the Calendar
export type Weekday = 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat' | 'sun'
/** .env entries that can be changed from the page */
export interface SettingValues {
  FRESHDESK_DOMAIN: string
  FRESHDESK_API_KEY: boolean // only whether there is one: the key never leaves the server
  TIMEZONE: string; SYNC_SECONDS: number; LOG_LEVEL: string; AGENT_SEARCH_TERMS: string
  MAX_REQUESTS_PER_MINUTE: number; QUOTA_RESERVE_PERCENT: number; QUOTA_RESERVE_OFF_HOURS: number
  TICKET_BASE_URL: string; BOT_AGENT_IDS: number[]
  HOLIDAYS: HolidayList; WORKDAYS: Weekday[]
  WORK_HOURS: string // "7-20"; "0-24" = always open, "22-6" = until the next morning
}
export type SettingName = keyof SettingValues

/** GET /api/settings · PUT {name: value}, only the ones to change; null = back to the .env */
export interface Settings {
  values: SettingValues    // in force
  defaults: SettingValues  // without the ones saved from the page: .env or default values
  saved: SettingName[]     // saved from the page
  locked: SettingName[]    // domain and time zone, once tickets have been downloaded
  suggest_timezone: boolean // nobody has chosen it yet
  agents: { id: number; name: string }[] // bots included
  db_path: string; allowed_hosts: string[]
}
/** POST /api/agents/refresh {domain, key and search terms not saved yet} */
export interface FoundAgents { agents: Settings['agents']; error: string | null } // error: technical detail, in English
export type SettingChanges = Partial<Record<SettingName, string | number[] | string[] | null>>
