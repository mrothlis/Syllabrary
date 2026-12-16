# Alert card: what each Syllabrary email means

Syllabrary emails administrators only when something needs a person. Health
alerts arrive as one email with a subject like **[Syllabrary] 1 problem needs
attention: Backups**, naming each problem; update reports start with
**[Syllabrary] Update report:**. Each email links to the **Site check** page,
which says how to fix it. Pin this next to your on-call list.

| The email names | What it means | What to do | How urgent |
|---|---|---|---|
| **Schedule sync** | Last night's course schedule sync failed or didn't run | Open **Schedule sync** in the admin for the reason. Usually the SIS view's password or address changed: fix the setting, then `sudo ./syllabrary.sh sync`. | Today. Syllabi still work; new sections are missing. |
| **Backups** | The nightly backup failed or is late | `sudo ./syllabrary.sh check` on the server; usually a full disk (delete old backups or add disk), then `sudo ./syllabrary.sh backup`. | Today. |
| **HTTPS certificate** | The certificate expires within 21 days or isn't trusted | Automatic certificates: `sudo ./syllabrary.sh logs caddy`. Your own certificate: install the renewed files. | Before it expires. |
| **Database is up to date** | A database update wasn't applied | `sudo ./syllabrary.sh restart` | Today; some pages may fail. |
| **Audit trail** | Someone changed audit records directly in the database | Tell your information security office **now**. Don't fix anything first. | At once. |
| **Updates** (in a problem email) | The weekly update job itself failed | `sudo ./syllabrary.sh check`, then `sudo tail -n 50 /var/log/syllabrary.log` | This week. The site keeps running. |
| **Update report: Installed a new version** (or **security patches**) | The Sunday job updated Syllabrary and every check passed | Nothing. Read the release notes if you're curious. | None. |
| **Update report: A newer version needs a person** | A new major version, or one with steps to do by hand, is waiting | Read the release notes, do the steps (with a change request if your process needs one: [change-request.md](change-request.md)), then `sudo ./syllabrary.sh update`. | Between terms. |
| **Update report: An update failed and was undone** | A new version didn't pass its checks; the old version and data were put back by themselves | Nothing is lost. Report it to the project ([SUPPORT.md](../../SUPPORT.md)); the next Sunday tries again. | None for the site. |
| Subject starts **Fixed:** | An earlier problem is resolved | Nothing. | None. |

**The site is down** (no email needed to notice): `sudo ./syllabrary.sh check`
says what's wrong and how to fix it. After an update: `sudo ./syllabrary.sh rollback`.

**Someone lost their phone** (two-factor sign-in): another administrator
deletes their row in **Admin, People, Two-factor sign-in**, or
`sudo ./syllabrary.sh manage reset_two_factor USERNAME`.

**You suspect a security incident:** follow your institution's incident
process and tell your information security office right away. To take the
site offline while you look: `sudo ./syllabrary.sh stop` (data is kept).
