import { t } from '@/i18n'

/** Name of a ticket status in Freshdesk; null = deleted or spam. */
export const statusName = (status: number | null) => (status === null ? t.statusDeleted : (t.statuses as Record<number, string>)[status] ?? t.statusOther(status))
