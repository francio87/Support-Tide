/** Time zones as people know them: "New York, Eastern Time (GMT-5)". What is saved is always the id, "America/New_York".
    The browser knows the names of the zones in the language of the page, but not those of the cities, which come from the id. */
import { t } from '@/i18n'
import { locale } from '@/i18n/language'

const { areas } = t.settings
/** Chrome leaves out UTC, which the server accepts. */
export const ZONES = [...Intl.supportedValuesOf('timeZone'), 'UTC']

/** "America"; `other` for UTC, US/Eastern or Etc/GMT+3. */
function areaOf(id: string) {
  const area = id.split('/')[0]!
  return area in areas ? area : 'other'
}

const inWords = (timeZone: string, timeZoneName: 'longGeneric' | 'shortOffset') =>
  new Intl.DateTimeFormat(locale, { timeZone, timeZoneName }).formatToParts(new Date()).find((p) => p.type === 'timeZoneName')!.value

/** The city comes first, because typing in a list looks for the beginning. The offset is that of today. */
export function zoneName(id: string): string {
  const place = areaOf(id) === 'other' ? id : id.split('/').at(-1)!.replaceAll('_', ' ')
  const name = inWords(id, 'longGeneric')
  // UTC has no other name: it would repeat the offset
  return `${name.startsWith('GMT') ? place : t.settings.zone(place, name)} (${inWords(id, 'shortOffset')})`
}

/** Every zone, by area. The one in use may be missing from the browser's list, which has only one id for each zone, often
    the old one: America/Buenos_Aires and not America/Argentina/Buenos_Aires. With the same name, the one in use stays. */
export function zonesByArea(inUse: string) {
  const zones = [...new Map([...ZONES, inUse].map((id) => [zoneName(id), id]))]
    .map(([name, id]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, locale))
  return Object.entries(areas).map(([area, label]) => ({ label, zones: zones.filter((z) => areaOf(z.id) === area) }))
}
