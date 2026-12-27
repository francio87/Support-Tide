import { en } from './en'
import { it } from './it'
import { language, type Language } from './language'

/** Every text of the interface, in the language of the page. English is the reference: a text missing elsewhere fails the build. */
export type Messages = typeof en
export const MESSAGES: Record<Language, Messages> = { en, it }
export const t = MESSAGES[language]
