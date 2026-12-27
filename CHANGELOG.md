# Changelog

What changes for those who use or install the dashboard, most recent first. The rules of the code, the choices already made and the known limits are in [AGENTS.md](AGENTS.md).

## 0.5.0, not released yet
First public version. What it does, page by page, is in the [guide](docs/GUIDE.md).

- **Public holidays** are now a list to choose from: Italy, United States, England and Wales, or Custom, where an administrator marks them in the Calendar. Before there were only the Italian ones. Removed: the days written as month-day and the value `none`. With `HOLIDAYS=none`, or with days such as `06-29`, in `.env` the app does not start: use `custom`, or a list, and the Calendar.
- **Working days** (`WORKDAYS`) can be chosen, for those who do not work from Monday to Friday, or work every day.
- **Working hours** (`WORK_HOURS`) can be chosen too: before, the quota to keep free always followed 7 to 20. Updates and imports both use them.
