# Who can work on a syllabus

Every syllabus has an **owner**, normally the instructor of record. This page
explains who else can edit or publish it, and how administrators give, limit,
take away and move that access. Every grant, change, removal and ownership
move is recorded in the audit trail (see [security.md](security.md#what-is-recorded)).

## Contents

1. [The rules in one table](#the-rules-in-one-table)
2. [Common situations](#common-situations)
3. [Sharing one syllabus (faculty)](#sharing-one-syllabus-faculty)
4. [Department and college access (administrators)](#department-and-college-access-administrators)
5. [Moving syllabi between people](#moving-syllabi-between-people)
6. [When the schedule changes](#when-the-schedule-changes)
7. [What is recorded](#what-is-recorded)

## The rules in one table

| Who | How they get it | Edit | Publish (or submit for review) | Approve waiting syllabi | Share with others |
|---|---|---|---|---|---|
| Owner | Started the syllabus as its instructor, or was given it | Yes | Yes | No | Yes* |
| Instructor of record | Listed on a covered section in the class schedule, with a linked sign-in | Yes | Yes | No | Yes* |
| Shared with, "Edit drafts" | The owner or an admin shares one syllabus | Yes | No | No | No |
| Shared with, "Edit and publish" | The owner or an admin shares one syllabus | Yes | Yes | No | No |
| Department or college editor, "Edit drafts" | An admin adds an access grant | Yes, every syllabus in the area; can also start them | No | No | No |
| Department or college editor, "Edit and publish" | An admin adds an access grant | Yes, every syllabus in the area; can also start them | Yes, without review | Yes | No |
| Department chair | An admin lists them as chair | No (dashboard only) | No | No | No |
| Administrator (staff) | Admin rights | Yes, everything | Yes | Yes | Yes |

\* Unless **Faculty can share their syllabi** is turned off in **Admin, Site settings**.
Administrators can always share.

"Publish" means publish when review is off, and submit for review when
review is on (**Require review** in Site settings). Only administrators and
"Edit and publish" department or college editors can approve.

Every grant can have an end date ("Access ends"). After that day it stops
working by itself; it stays listed, marked "Ended", until someone removes it.

## Common situations

| Situation | What to do |
|---|---|
| Team-taught section (two or more instructors) | Nothing. Every instructor of record can edit and publish the same syllabus. |
| A TA or co-author helps with the text | The owner opens **Sharing** on the syllabus and adds them, usually with "Edit drafts" and an end date. |
| A department assistant enters syllabi for faculty | An admin adds an access grant for the department, "Edit drafts". The assistant uses **Start** and **Edit** on the compliance dashboard. Syllabi they start belong to the instructor of record. |
| A chair or dean should edit or approve | An admin adds a department (chair) or college (dean) grant, "Edit and publish". Being chair alone gives only the dashboard. |
| The instructor changes in the schedule | Nothing. The next schedule sync gives the syllabus to the new instructor if they can sign in; until then the new instructor can still edit it once they sign in. |
| An instructor leaves | An admin uses **Reassign syllabi** to move their syllabi to someone else, then turns the old account off. Published versions keep their history. |
| An adjunct can't use campus sign-in | An admin creates a login for them (**Admin, Instructors, Create logins**). Everything above works for local logins too. |
| Access for a limited time | Set "Access ends". Remove it early from the Sharing page or the admin. |
| An admin fixes something for an instructor | Admins can edit any syllabus. The audit trail records the admin, not the instructor, as the person who made the change. |

The person you share with needs an account first: with campus sign-in, ask
them to sign in once; otherwise an admin creates one (**Admin, Users**, or
**Create logins** for instructors in the schedule).

## Sharing one syllabus (faculty)

On **My syllabi**, each syllabus you own or teach has a **Sharing** button.
The Sharing page lists everyone who can work on the syllabus and why: the
owner, every instructor of record, department or college editors, and the
people it is shared with. To add someone, type their email address or
username, choose **Edit drafts** or **Edit and publish**, and optionally an
end date and a note. **Remove** takes access away at once.

People you share with see the syllabus in their own **My syllabi**, marked
"Shared with you", with the owner's name. With "Edit drafts" they can change
any step, but the review page tells them publishing is up to the owner, and
they cannot delete the draft or discard changes.

![The Sharing page for Alex Example's ENGL 1102 syllabus: the owner and administrators listed under Automatically, the English department assistant under Through department access, Jamie Helper shared with "Edit drafts" until May 7, 2027, and the form to share with someone else.](screenshots/guide/faculty-sharing.jpg)

![The review page as Jamie Helper sees it: a notice at the top says they can edit the syllabus but publishing it is up to Alex Example, above the list of required sections still to fill in.](screenshots/guide/ta-review.jpg)

![My syllabi for Jamie Helper, a teaching assistant: Alex Example's ENGL 1102 draft marked "Shared with you (edit drafts, until May 7). Owner: Alex Example", with Edit and Preview buttons but no Delete draft.](screenshots/guide/ta-my-syllabi.jpg)

## Department and college access (administrators)

Open **Admin, Access grants, Add**. Choose the person, then exactly one of:

- **Syllabus**: one syllabus (the same as faculty sharing).
- **Department**: every syllabus for the department's courses (its subject
  prefixes, plus or minus single courses moved on the
  [Departments page](departments.md)), now and in future terms. A course
  moved to another department moves its syllabi with it at once.
- **College or school**: every syllabus in every department of that college.

Then choose the level, an optional end date and a note. Grants can also be
added on a department's or college's admin page ("Department editors",
"College editors") and on a syllabus's admin page ("Shared with").

Department and college editors get the **Compliance** menu item, showing
their area, with **Start** (sections with no syllabus) and **Edit** (and
**Review** for syllabi waiting for review) in the Actions column. Their own
**My syllabi** page points them there, because a department can have hundreds
of sections.

![The compliance dashboard as the English department assistant sees it, filtered to sections not yet published, with Start links for three sections and an Edit link for a draft.](screenshots/guide/assistant-compliance.jpg)

![The Access grants list in the admin, showing jamie.helper with "Edit drafts" on the ENGL 1102 Spring 2027 syllabus until May 7, 2027, granted by alex.example, and lee.office with "Edit drafts" for all of the Department of English, granted by admin.](screenshots/guide/admin-access-grants.jpg)

## Moving syllabi between people

**Reassign syllabi** (`/manage/reassign/`, linked from the compliance
dashboard for administrators) moves every syllabus one person owns to
another, or only one term's. The first click shows what would move; tick the
box and click again to move them. The old account may already be turned off.

The same page has **Match owners**: it gives each syllabus whose owner no
longer teaches any of its sections to a current instructor of record who can
sign in. Use it after creating logins or importing old syllabi. In **Admin,
Syllabi**, the action **Give selected syllabi to their current instructor of
record** does the same for the ones you tick, and the **Owner** field can be
changed by hand.

![The Reassign syllabi page with From, To and Term fields and a Show what would move button, and below it the Match owners form.](screenshots/guide/admin-reassign.jpg)

## When the schedule changes

Who teaches a section comes from the class schedule (the nightly `sync_sis`,
or a CSV upload as a fallback). When a sync changes a section's instructors:

- the new instructors can edit and publish its syllabus as soon as they can
  sign in, and the old instructor can no longer edit it unless they still own
  it or were given access;
- if the owner no longer teaches any section the syllabus covers and a new
  instructor can sign in, the syllabus moves to that instructor (the sync
  reports how many moved).

A syllabus that a department assistant or admin started belongs to the
instructor of record if they can sign in, and otherwise to the person who
started it until a sync or **Match owners** moves it.

## What is recorded

| Event | When |
|---|---|
| `access.granted` | Someone is given access (who, to what, level, end date, note, and who gave it) |
| `access.changed` | A grant's level, end date or note changes |
| `access.removed` | A grant is removed, including when its syllabus, department or college is deleted |
| `syllabus.owner_changed` | A syllabus moves to another owner, with the old and new owner and the reason (schedule change, reassignment, admin action or admin edit) |
| `syllabus.created` | Includes the owner, which shows when someone started a syllabus for an instructor |

A grant ending on its end date is not an event: it simply stops working.
