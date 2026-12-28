# Changelog

What changes for those who use or install the dashboard, most recent first. The rules of the code, the choices already made and the known limits are in [AGENTS.md](AGENTS.md).

## 0.5.1, not released yet
- **An API key is saved only if it can do what the dashboard needs**: read the list of tickets, their replies and the search. Before, it was enough that Freshdesk recognized it: with a key that could not read the replies, these were missing from the numbers without any warning. A key entered without the domain is no longer saved either, because it cannot be tried. **Check** tries the same things. A key with an accented letter or an invisible character, or a domain that is too long, now gets a clear message instead of a technical one.
- **Italian texts**: tickets are always "assegnati" to an agent, no longer "in carico" in some places, and always "inclusi" in a number, no longer "compresi". The same thing now has the same name everywhere.
- **Guide and README** follow the latest version: "update" instead of "sync" also for the bots, and working days and public holidays among the Settings. The README also links how to update and how to make a backup.
- **AGENTS.md is about 40% shorter**, for those who change the code. Removed: what the comments in the code or the guide already explain. The rules, the choices already made and the known limits stay.
- **The Dev Container saves everything in its own folder**, `data-dev/`, no longer in `data/`: to start again from an empty installation, stop it and delete that folder. If you already use the Dev Container, run `dcstop`, then `mv data data-dev` to keep what you have, and create the container again: `dcdown && dcup`.
- **Trying a change no longer touches the running dashboard**, for those who change the code: `npm --prefix frontend run check` checks the types and builds in `/tmp`, while `run build` replaces the interface in use. The server tests now delete their temporary folder and leave no cache files in the project.
- **The checks open every page in a real browser**, for those who change the code: they sign in, look for errors, missing content and blank charts, on the image just built. Before, a page that stayed blank after an update passed all the checks.
- **A change to the release or to the cleanup of the old images is tried before the merge**, for those who change the code: the pull request runs the same steps without publishing or deleting anything for real. Before, they ran for the first time after the merge.
- **The checks also look at the types of the server and of its tests**, for those who change the code: a wrong name, a missing argument or a setting that does not exist now stop the pull request, even in lines that no test runs. In the server, an argument of the wrong type does too. The tool is Pyright: `npm ci` installs it, and an editor can use the same one, `frontend/node_modules/.bin/pyright-langserver`. There, a search for the uses of a function also finds those in the tests.

## 0.5.0
First public version. What it does, page by page, is in the [guide](https://github.com/francio87/support-tide/blob/main/docs/GUIDE.md).

- **Public holidays** are now a list to choose from: Italy, United States, England and Wales, Custom, where an administrator marks them in the Calendar, or None. Before there were only the Italian ones. Removed: the days written as month-day. With days such as `06-29` in `HOLIDAYS`, in `.env`, the app does not start: use a list, or `custom`, and the Calendar.
- **Working days** (`WORKDAYS`) can be chosen, for those who do not work from Monday to Friday, or work every day.
- **Working hours** (`WORK_HOURS`) can be chosen too: before, the quota to keep free always followed 7 to 20. Updates and imports both use them.
- **Clearer texts** in the whole interface, in English and Italian: shorter sentences, and one name for each thing. The "sync" is now always called "update". No number or calculation changes.
- **Ready-made Docker image**, for Intel and ARM: `ghcr.io/francio87/support-tide`. A server downloads it instead of building it. The [guide](https://github.com/francio87/support-tide/blob/main/docs/GUIDE.md#-updating) has the new commands for updating.
- **The name is now Support Tide**, and `support-tide` in addresses, image and files. If you already have data, **stop the dashboard before updating** (on a server: `docker compose down`, with the `-f` you use) and rename the files in `data/` that start with `supporttide`, so that they start with `support-tide`: `supporttide.db` becomes `support-tide.db`, and the same for `supporttide.db.key`. Otherwise the dashboard starts empty; the old files stay where they are. If `DB_PATH` is in your `.env`, change it there too. Everyone has to sign in again.
- **Every version is fixed**, and the image can be built again identical. Removed: the update of the system packages at every build. The fixes now arrive with the updates of the base image.
- **Automatic checks** on every pull request: tests on Python 3.11 and 3.15, interface, and the image started on Intel and ARM.
