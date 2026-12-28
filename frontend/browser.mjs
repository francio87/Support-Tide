/* Opens every page in a real Chrome, as a person would, and fails if one gives an error, stays empty or has a blank chart.
   Then it clicks every part of the Settings, and fails if it is not the one marked in the column on the left. It changes one
   without saving, and fails if a way of leaving does not ask first. It saves a 0, and fails if the page takes it for an empty field.
   It saves an address for the ticket links, and fails if the links do not open it. It saves a group of agents and edits it, and
   fails if this changes the agents selected or the address.
   It fails if the page does not show PREVIEW, which says where a trial image comes from, after the version and on the same line.
   At the end it chooses every theme, and fails if one does not change the page.
   ADMIN_PASSWORD=... node browser.mjs http://127.0.0.1:8000
   The dashboard must be a new one, with the made-up data of backend/tests/bench.py: it signs in as admin and changes the password.
   CHROME is the command that starts the browser, if it is not google-chrome. */
import { spawn } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const PERIOD = 'period=month&from=2026-12-01&to=2026-12-31' // the made-up data ends on 24 December 2026
/** Address, what must be there but not in the page before, or that one would be enough, how many charts at least. */
const PAGES = [
  [`/activity?${PERIOD}`, 'Agent Name 9001', 1],
  ['/waiting', 'Who has waiting customers', 0],
  [`/agent/9001?${PERIOD}`, 'Agent Name 9001', 1],
  ['/calendar', 'January', 0],
  ['/settings', 'Rome, Central European Time (GMT+', 0], // the time zone by name, locked because there are tickets
  ['/users', '(you)', 0],
  ['/account', 'New password', 0],
]
/** How many charts are drawn: those whose canvas has more than one color. */
const DRAWN = `[...document.querySelectorAll('main canvas')].filter((c) => c.width && new Set(new Uint32Array(c.getContext('2d').getImageData(0, 0, c.width, c.height).data.buffer)).size > 1).length`
/** Labels of a field that does not exist: a click on them does nothing, and a screen reader does not read them. */
const LOOSE = `[...document.querySelectorAll('main label[for]')].filter((l) => !l.control).map((l) => l.innerText)`
const url = process.argv[2]
const password = process.env.ADMIN_PASSWORD
const profile = mkdtempSync(join(tmpdir(), 'browser-'))
const [command, ...options] = (process.env.CHROME ?? 'google-chrome').split(' ')
const chrome = spawn(command, [...options, '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--window-size=1400,1000', 'about:blank'])

// whatever happens it ends: without an answer from Chrome it would wait forever
setTimeout(() => { console.log('FAILED  Not finished after 60 seconds'); chrome.kill(); process.exit(1) }, 60_000).unref()

const port = await new Promise((resolve, reject) => {
  let text = ''
  chrome.stderr.on('data', (d) => { const found = (text += d).match(/DevTools listening on ws:\/\/[^:]+:(\d+)/); if (found) resolve(found[1]) })
  chrome.on('error', reject)
  chrome.on('exit', () => reject(new Error(`Chrome did not start:\n${text}`)))
})
const tab = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === 'page')
const socket = new WebSocket(tab.webSocketDebuggerUrl)
await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject })

let problems = []
let questions = 0 // asked by the page or by the browser: the answer is always no
let last = 0
const waiting = new Map()
socket.onmessage = ({ data }) => {
  const { id, method, params, result, error } = JSON.parse(data)
  if (id) { waiting.get(id)(error ? Promise.reject(new Error(error.message)) : result); waiting.delete(id) }
  if (method === 'Page.javascriptDialogOpening') { questions++; void send('Page.handleJavaScriptDialog', { accept: false }) }
  // the errors of the page, those of the browser (a file or an answer that did not arrive) and what Vue writes in the console
  if (method === 'Runtime.exceptionThrown') problems.push(params.exceptionDetails.exception?.description ?? params.exceptionDetails.text)
  if (method === 'Log.entryAdded' && params.entry.level === 'error') problems.push(`${params.entry.text} ${params.entry.url ?? ''}`)
  if (method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(params.type)) problems.push(params.args.map((a) => a.description ?? a.value).join(' '))
}
const send = (method, params = {}) => new Promise((resolve) => {
  const id = ++last
  waiting.set(id, resolve)
  socket.send(JSON.stringify({ id, method, params }))
})
async function run(expression) {
  const { result, exceptionDetails } = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text)
  return result.value
}
async function until(expression, what) {
  for (const end = Date.now() + 15_000; Date.now() < end; await new Promise((r) => setTimeout(r, 100))) if (await run(expression)) return
  throw new Error(`${what}. The page says:\n${await run('document.body.innerText.slice(0, 1500)')}`)
}
async function type(selector, text) {
  await run(`document.querySelector(${JSON.stringify(selector)}).focus()`)
  await send('Input.insertText', { text })
}
const click = (selector) => run(`document.querySelector(${JSON.stringify(selector)}).click()`)

let failed = false
try {
  for (const domain of ['Runtime', 'Log', 'Page']) await send(`${domain}.enable`)
  await send('Page.navigate', { url })
  await until(`document.querySelector('[name=username]')`, 'The sign-in page did not open')
  problems = problems.filter((p) => !p.includes('401')) // nobody is signed in yet: the page asks, and the server says so
  await type('[name=username]', 'admin')
  await type('[name=password]', password)
  await click('form button')
  await until(`document.querySelectorAll('[autocomplete=new-password]').length === 2`, 'The page did not ask to change the temporary password')
  await run(`document.querySelector('form [data-tip]').dispatchEvent(new MouseEvent('mouseover', { bubbles: true, clientX: 1 }))`)
  await until(`document.querySelector('#tooltip')`, 'The ⓘ next to the new password shows nothing')
  await type('[autocomplete=current-password]', password)
  const chosen = `${crypto.randomUUID()}!`
  await run(`document.querySelectorAll('[autocomplete=new-password]')[1].id = 'repeat'`)
  await type('[autocomplete=new-password]', chosen)
  await type('#repeat', chosen)
  await click('form .btn-primary')
  await until(`document.querySelector('header nav')`, 'The dashboard did not open after the sign-in')

  const VERSION = `document.querySelector('header .text-lead span')`
  await until(VERSION, 'The version is missing')
  const version = await run(`${VERSION}.innerText`)
  if (version.replace(/^\d+\.\d+\.\d+ ?/, '') !== (process.env.PREVIEW ?? '')) throw new Error(`The page shows "${version}", PREVIEW is "${process.env.PREVIEW ?? ''}"`)
  const oneLine = await run(`((v, name) => v.getClientRects().length === 1 && v.offsetTop < name.offsetTop + name.offsetHeight)(${VERSION}, document.querySelector('header .text-lead a'))`)
  if (!oneLine) throw new Error(`"${version}" does not fit on the line of the name`)
  console.log(`ok      version ${version}`)

  for (const [path, text, charts] of PAGES) {
    try {
      await run(`location.hash = ${JSON.stringify(path)}`)
      await until(`document.querySelector('main').innerText.includes(${JSON.stringify(text)})`, `"${text}" is missing`)
      await until(`${DRAWN} >= ${charts}`, 'A chart is blank')
      const loose = await run(LOOSE)
      if (loose.length) problems.push(`Labels without their field: ${loose.join(', ')}`)
      if (problems.length) throw new Error(problems.join('\n'))
      console.log(`ok      ${path}  charts: ${await run(DRAWN)}`)
    } catch (e) {
      failed = true
      console.log(`FAILED  ${path}\n${e.message}`)
    }
    problems = []
  }

  // in a tall window, where the last parts cannot reach the top: scrolling alone would mark another one
  await send('Emulation.setDeviceMetricsOverride', { width: 1400, height: 1400, deviceScaleFactor: 1, mobile: false })
  await run(`location.hash = '/settings'`)
  await until(`document.querySelector('#settings-app')`, 'The settings are missing')
  const PARTS = `[...document.querySelectorAll('aside li button')]`
  const parts = await run(`${PARTS}.length`)
  for (let i = parts - 1; i >= 0; i--) {
    await run(`${PARTS}[${i}].click()`)
    await run(`new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`) // the page has moved
    const marked = await run(`${PARTS}.map((b, i) => (b.ariaCurrent ? i : -1)).filter((i) => i >= 0).join()`)
    if (marked !== String(i)) throw new Error(`Settings: part ${i} was clicked, marked: ${marked || 'none'}`)
  }
  if (parts < 2) throw new Error(`Settings: ${parts} parts in the column`)
  console.log(`ok      ${parts} parts of the settings`)
  await send('Emulation.clearDeviceMetricsOverride')

  // with a change not saved, every way of leaving asks first. Answering no, page, title and change are still there
  await run(`document.querySelector('#SYNC_SECONDS').select()`)
  await send('Input.insertText', { text: '77' })
  await until(`document.querySelector('form .btn-primary')`, 'There is no button to save')
  const WAYS = {
    'a link': `document.querySelector('aside [href="#/users"]').click()`,
    'Sign out': `document.querySelector('#user-menu > button').click()`,
    'another language': `{ const s = document.querySelector('#user-menu select'); s.value = 'it'; s.dispatchEvent(new Event('change', { bubbles: true })) }`,
    'a reload': `location.reload()`,
  }
  for (const [way, script] of Object.entries(WAYS)) {
    questions = 0
    await send('Runtime.evaluate', { expression: script, userGesture: true }) // the browser asks only those who have used the page
    await new Promise((r) => setTimeout(r, 500))
    const left = await run(`[location.hash, document.title, document.querySelector('#SYNC_SECONDS')?.value].join()`)
    if (questions !== 1 || left !== '#/settings,Settings · Support Tide,77') throw new Error(`Leaving the Settings with ${way}: ${questions} questions, then ${left}`)
  }
  console.log(`ok      ${Object.keys(WAYS).length} ways of leaving the settings`)
  await click('form .btn:not(.btn-primary):not([aria-label])')
  await until(`!document.querySelector('form .btn-primary')`, 'The change was not discarded')

  // 0 is a value like the others: it is saved, and the field still cannot be left empty
  const ZERO = `document.querySelector('#QUOTA_RESERVE_PERCENT')`
  await run(`${ZERO}.select()`)
  await send('Input.insertText', { text: '0' })
  await until(`document.querySelector('form .btn-primary')`, 'There is no button to save')
  await click('form .btn-primary')
  await until(`!document.querySelector('form .btn-primary')`, 'The settings did not save 0')
  const zero = await run(`[${ZERO}.value, ${ZERO}.required].join()`)
  if (zero !== '0,true') throw new Error(`A quota to keep free of 0, value and required: ${zero}`)
  console.log('ok      0 as the quota to keep free')

  // the browser skips a pattern it cannot read, so a wrong address must really be refused. A name alone is enough:
  // the page then shows the complete address, and the links open it
  const ADDRESS = `document.querySelector('#TICKET_BASE_URL')`
  for (const [text, valid] of [['javascript:alert(1)', false], ['helpdesk.example.com', true]]) {
    await run(`${ADDRESS}.select()`)
    await send('Input.insertText', { text })
    if (await run(`${ADDRESS}.checkValidity()`) !== valid) throw new Error(`Settings: as an address for ticket links ${text} is ${valid ? 'refused' : 'accepted'}`)
  }
  await click('form .btn-primary')
  await until(`${ADDRESS}.value === 'https://helpdesk.example.com' && !document.querySelector('form .btn-primary')`, 'The complete address was not saved')
  await run(`location.hash = '/waiting'`)
  await until(`document.querySelector('main a[href^="https://helpdesk.example.com/a/tickets/"]')`, 'The links to the tickets do not open the address saved')
  console.log('ok      address for ticket links')

  await run(`location.hash = ${JSON.stringify(PAGES[0][0])}`)
  await until(`document.querySelector('main canvas')`, 'The chart is missing')

  // the pencil of a group changes its name and its agents together, not what is selected
  const TICKED = `document.querySelectorAll('aside li [type=checkbox]:checked').length`
  await click('aside li input')
  await click('aside section .link')
  await until(`document.activeElement.matches('aside form input')`, 'Save selection did not open its form')
  await send('Input.insertText', { text: 'First name' })
  await click('aside form .btn-primary')
  await until(`document.querySelector('[aria-label="Edit First name"]')`, 'The new group is missing, or it has no Edit button')
  const STATE = `localStorage['support-tide.selectedAgents'] + location.hash`
  const before = await run(STATE)
  await click('[aria-label="Edit First name"]')
  await until(`document.activeElement.matches('aside form input') && ${TICKED} === 1`, 'Edit did not open the group with its agent')
  await send('Input.insertText', { text: 'Second name' })
  await click('aside li [type=checkbox]:not(:checked)')
  await until(`${TICKED} === 2`, 'The agent was not added to the group')
  await click('aside form .btn-primary')
  await until(`!document.querySelector('aside form') && ${TICKED} === 1`, 'The group was not edited, or the list does not show the selection again')
  const group = await run(`fetch('api/groups').then((r) => r.json()).then(([g]) => g.name + ', agents: ' + g.ids.length)`)
  if (group !== 'Second name, agents: 2' || await run(STATE) !== before) throw new Error(`After editing a group: ${group}. Selection and address were ${before}, now ${await run(STATE)}`)
  console.log('ok      a group saved and edited')

  // every theme of the picker must be applied at once, with colors of its own, and the chart must not be blank
  const seen = new Set()
  const themes = await run(`document.querySelectorAll('#theme-menu fieldset input').length`)
  for (let i = 0; i < themes; i++) {
    await run(`document.querySelectorAll('#theme-menu fieldset input')[${i}].click()`)
    seen.add(await run(`getComputedStyle(document.body).backgroundColor`))
    await until(DRAWN + ' >= 1', 'A chart is blank')
  }
  if (themes < 2 || seen.size !== themes || problems.length) throw new Error([`${themes} themes, ${seen.size} different pages`, ...problems].join('\n'))
  console.log(`ok      ${themes} themes`)
} catch (e) {
  failed = true
  console.log(`FAILED  ${[e.message, ...problems].join('\n')}`)
}
void send('Browser.close')
await new Promise((resolve) => chrome.once('exit', resolve))
rmSync(profile, { recursive: true, force: true })
process.exit(failed ? 1 : 0)
