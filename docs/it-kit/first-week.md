# First-week checklist, after `setup`

For whoever ran `sudo ./syllabrary.sh setup`. Most of this takes minutes.

| | Task | Who | Done |
|---|---|---|---|
| 1 | Copy the **backup passphrase** to your password manager or vault (`sudo cat /opt/syllabrary/backup-passphrase`). | IT | ☐ |
| 2 | Save the administrator's **recovery codes** (shown when two-factor sign-in was set up) in the same place. | IT | ☐ |
| 3 | Ask for the server's `/opt/syllabrary/backups/` folder to be included in the regular server backups, so a copy lives off the server. | IT | ☐ |
| 4 | Confirm the test email arrived, and that the alert address is a shared mailbox or list, not one person. | IT | ☐ |
| 5 | On the repository's GitHub page: **Watch**, **Custom**, tick **Releases** and **Security alerts**. | IT | ☐ |
| 6 | Open the admin home page: the **Site health** line. Fix anything red on **Site check**. | IT | ☐ |
| 7 | Hand the **Get started** page to the functional owner (registrar or academic affairs): branding, template, policy text, departments. | Functional owner | ☐ |
| 8 | Connect the course schedule (read-only SIS views or Banner class search), then `sudo ./syllabrary.sh schedule-jobs` again and answer **yes** to the nightly sync. | IT, with a database administrator | ☐ |
| 9 | Decide single sign-on now or after the pilot. If now: [single-sign-on.md](../single-sign-on.md). | IT and functional owner | ☐ |
| 10 | Put the [alert card](alert-card.md) next to the on-call list, and add the [restore test](restore-test.md) to next year's calendar. | IT | ☐ |
