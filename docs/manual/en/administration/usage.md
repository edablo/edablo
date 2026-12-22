<!-- covers: screen:usage -->
<!-- settings: pages/UsagePage.jsx -->
# Usage

**Workspace → Usage** shows how much of the plan your workspace uses. Only the **owner** sees it. It cannot be given to a role.

The screen exists where there are plans: on an installation that we host, and in a self-hosted installation for [many companies](companies.md). An installation for one company has no plans and no such screen.

![Usage screen](../../../screenshots/screen-usage.png)

At the top of **Usage** stands the name of the plan, or **No plan** when nobody set one. Without a plan there are no limits, and the bars show only numbers.

| Bar | What is counted |
|---|---|
| Records | All rows in all tables |
| Storage GB | Uploaded files and the database together |
| Users | Accounts of the workspace |
| AI credits (month) | Credits spent by AI features since the 1st of the month |
| Traffic GB (month) | Data sent to browsers since the 1st of the month |
| Databases | The number of databases |

- A bar turns amber at 80% and red at 100%.
- The numbers are measured once an hour.
- Only two limits stop something. At the limit of databases no new database can be added. When the AI credits are used up, AI pauses until the next month. Everything else goes on working.
- Only the operator can change a limit. On an installation that we host write to support.
