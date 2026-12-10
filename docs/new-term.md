# Start a new term

Each term, someone has to make sure the new schedule is in, the template and
policy statements are current, faculty can sign in and know to start, and
syllabi actually get posted. The **Start a new term** page walks through it.

Open it from **Get started** (under *After setup*) or from **Site check**, or
go to `/manage/new-term/`. Only staff (administrators) can open it.

![The Start a new term checklist for Spring 2027](screenshots/guide/admin-new-term.jpg)

## Choosing the term

The page opens on the next term to start (the earliest term whose start date
is today or later). Pick another one from **Term** and press **Show**. Each
term keeps its own checklist, so last term's ticks don't carry over.

## The steps

Steps with a live status tick themselves when the work is done. The others
need a person's judgement, so you press **Mark done** once you have checked
them (and **Mark not done** to undo). The page shows who marked each one and
when, and both are in the audit trail (`term.step_marked`,
`term.step_unmarked`).

| Step | Ticks when | Where it takes you |
|---|---|---|
| 1. Check the site is healthy | Nothing on [Site check](site-health.md) is red. | Site check |
| 2. Load the term's course schedule | The term has sections. With a live connection the nightly sync brings a new term in by itself once it is in the SIS. A warning appears when `SIS_SYNC_TERMS` leaves the term out, so the nightly sync wouldn't update it. | Schedule sync, or Import schedule (the fallback when no connection is set up) |
| 3. Give every subject a department | Only when you use departments: every course in the term belongs to a department, so chairs see all their sections. Lists the subjects that don't. | [Departments](departments.md) |
| 4. Check the term's start and end dates | Both dates are set. The compliance dashboard and syncs use them to know which term is current. | The term in the admin |
| 5. Review the syllabus template | You mark it done. Update help text, required sections and locked wording. Changes apply to syllabi from now on. | The template in the admin |
| 6. Review shared policy text | You mark it done. Shows how many shared statements are in use and when one last changed. | Shared syllabus text |
| 7. Make sure instructors can sign in | Single sign-on is on, or every instructor teaching the term has a login. | Instructors, filtered to those without a login (select them, then **Create logins**) |
| 8. Tell faculty their syllabi are open | You mark it done. | A list of the term's instructors and emails (CSV), and a message to copy |
| 9. Follow progress on the compliance dashboard | Every section of the term has a published syllabus. Shows how many do so far. | The [compliance dashboard](compliance.md) for the term |

## Telling faculty

Step 8 has:

- **Download the instructor list (CSV)**: each instructor teaching the term,
  their email, and whether they have a login. Open it in Excel and paste the
  addresses into your email's Bcc line, or use it for a mail merge. The
  download is in the audit trail as `export.term_instructors`.
- **A message to copy into your email**: a short note with the site's
  address, how to copy last term's syllabus forward (**Copy to another
  term**) or start a new one, and the first day of classes. Press **Copy the
  message**, then edit it as you like. The help contact from **Site
  settings** is included when you have one.

Syllabrary doesn't send this message itself; you send it from your own email.

## A suggested timeline

| When | What |
|---|---|
| As soon as the term is in your SIS | Steps 1 to 4. |
| Six to eight weeks before classes | Steps 5 to 7. |
| Four to six weeks before classes | Step 8. |
| Weekly until classes start | Step 9, following up with departments that are behind. |
