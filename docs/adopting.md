# For decision makers: adopting Syllabrary

A one-page brief for provosts, registrars, deans and CIOs deciding whether to
pilot or adopt Syllabrary. Technical words are explained in the
[glossary](glossary.md).

## What it does

Syllabrary is free, open-source software for writing and publishing course
syllabi.

- **Faculty** fill in a guided, step-by-step form. Course details come from
  the course schedule, and institution, college and department policy text
  appears on its own, locked where it must not change.
- **Published syllabi** go into a searchable public library with one
  permanent web address per class section, which the LMS links to.
- **Registrars, deans and chairs** see which sections have a published
  syllabus, by department, with an export for follow-up.

The [feature guide](feature-guide.md) shows every screen.

## What it stores, and what it doesn't

| Stored | Public? |
|---|---|
| The course schedule: terms, sections, meeting times, rooms, instructors of record | Yes, alongside published syllabi |
| Instructor names | Yes, on their published syllabi |
| Instructor emails | Only if you turn on the site setting, your template shows them, or an instructor chooses to on their optional CV |
| Syllabus text, and every published version | Published versions, yes (a public archive, on purpose). Drafts, no |
| Faculty CVs (optional feature, off by default) | Only if each faculty member opts in |
| Logins for faculty and staff | No |

**It stores no student records**: no student accounts, grades, rosters or
class lists, and it never asks the SIS or LMS for them. When a student opens
a syllabus from the LMS, Syllabrary keeps no record of who they are.
Syllabrary only reads the schedule from your systems; it never writes to the
SIS or LMS. Details are in [Security, privacy and operations](security.md).

## Where it runs and who does the work

Your institution runs Syllabrary on its own server or cloud account, so the
data stays where you put it. The project's maintainers have no access to any
installation.

| Option | Good for |
|---|---|
| A Linux virtual machine with Docker (recommended, most tested) | Any institution or cloud; one helper command does setup, HTTPS, backups and updates |
| A Linux server without Docker | Institutions where Docker isn't allowed |
| Windows Server with IIS | Windows-based IT shops |
| Azure, AWS or Google Cloud | Institutions already using one of these clouds |

A small virtual machine (2 CPU cores, 4 GB of memory, 40 GB of disk) is
enough for a few thousand sections. The database can be the one included,
or PostgreSQL, Microsoft SQL Server or MySQL run by your IT department. See
[Install Syllabrary: choose your setup](INSTALL.md).

**Staff time.** The documentation is written for someone with little
systems experience. What it says about time:

- **Installing** on a Linux server with Docker: the guide plans on about two
  hours of hands-on time, plus however long IT takes to provide the server,
  web address and firewall openings.
- **Single sign-on**: about 15 minutes to send the request, a few
  days for your identity team, and about 15 minutes to finish.
- **The instructor directory** (optional, recommended with single sign-on
  when the schedule lacks some instructors' emails): a request to IT staff
  for a read-only view (or web address), then a few settings and a test
  command. Not timed:
  it depends on how IT provides the table.
- **The department table** (recommended; with Banner 9, its public course
  catalog fills departments in until the table is ready): a request to IT staff for a read-only
  view of each course's department and college, then a few settings and a
  test command. Fixing departments by hand on the Departments page takes
  minutes.
- **Connecting the schedule**: a request to IT staff for two read-only
  views (the request and an example view are written for you), then two
  settings and a test command; after that it runs every night. If you use
  Banner 9 class search instead, the first read runs on its own for roughly
  40 minutes per 1,000 courses. A one-off CSV upload is quick, for a pilot
  before a connection exists.

Other work is described in the guides but not timed, because it depends on
your institution: agreeing the syllabus template and approved policy wording,
entering departments and chairs, registering the LMS tool (your LMS
administrator), and getting approvals. **Ongoing**, backups, health checks,
the schedule sync, security patches and new versions install on their own
(each update backs up, checks the site, rolls itself back if the check fails,
and emails what it did); someone glances at the admin home page's Site health
line monthly, installs the rare release that needs steps by hand, and is the
first contact for faculty questions. No server to spare? Deploy to Azure runs
it on Azure's managed services. [For IT leaders](for-it-leaders.md) estimates
the hours (about 8 to 24 to set up, about 1 a month, under an hour a term)
and sets out who does what in test and production.

## Security and accessibility status

- **Security.** [Security, privacy and operations](security.md) covers what
  is stored, who can do what, sign-in, the audit trail, backups, how data
  flows, privacy and data protection, and answers for a security
  questionnaire such as the HECVAT. Vulnerabilities are reported privately
  ([SECURITY.md](https://github.com/mrothlis/syllabrary/blob/main/SECURITY.md)).
  Every change is tested automatically, including a scan of every software
  package for known vulnerabilities.
- **Accessibility.** Built for WCAG 2.1 AA. The
  [accessibility conformance report](accessibility.md) is a **draft**:
  automated and code checks are done, but manual testing with screen readers
  is not yet done. Your accessibility office should complete those checks
  before go-live.

## License and cost

Syllabrary is free under the [MIT License](https://github.com/mrothlis/syllabrary/blob/main/LICENSE):
no license fee, no per-user or per-section charge, and you may use, change
and share it. **What you pay for** is hosting (a small virtual machine, on
your own servers or in a cloud) and staff time to install, configure and keep it
updated.

Your institution's review of new software usually still applies to free
software: ask your contracts or purchasing office what it needs.

## Support model

Support is from the community: the documentation, and
[GitHub issues](https://github.com/mrothlis/syllabrary/issues) answered by
the maintainers and other users. **There is no vendor, no paid support and
no service-level agreement (SLA)** yet. Plan for a person at your own institution
who can run the install guides. See
[SUPPORT.md](https://github.com/mrothlis/syllabrary/blob/main/SUPPORT.md)
and, for how the project is run and how an institution can help maintain it,
[GOVERNANCE.md](https://github.com/mrothlis/syllabrary/blob/main/GOVERNANCE.md).

**Project status.** Syllabrary is an alpha release (version 0.9.1-alpha), so
expect changes before 1.0. It has been
tested end to end on fresh Linux servers, but it has not yet run in production at an
institution. LMS integration has been tested only against a
public LTI test platform, and single sign-on not yet with a live institutional
identity provider. A pilot is the right first step.

## A suggested pilot

One department, one term:

1. **Choose** one department and a term that
   starts a few months away. Name a faculty lead and an IT contact.
2. **Try it** first on a laptop with fictional data, about 20 minutes, to
   see what faculty will see:
   [try it on Windows or Mac](install/linux-docker.md#appendix-a-try-it-on-your-own-windows-or-mac-computer).
3. **Start the reviews** in the checklist below; they usually take longest.
4. **Install** a pilot server following [the install guide](INSTALL.md),
   with faculty signing in with Syllabrary passwords at first.
5. **Set up**: your name and colors, the syllabus template with your
   approved policy text, the department and its chair, and the term's
   schedule, connected live to your SIS if IT can provide the read-only
   views in time, or from a one-off CSV export for the pilot
   ([set-up guide](install/set-up.md)).
6. **Faculty write** their syllabi; send them your site's one-page quick
   start (`/help/quick-start/`, or **Help** in the menu) and the
   [feature guide](feature-guide.md). Students use the plain link from each
   course in the LMS (no LMS setup needed).
7. **Review** at the end of the term: what share of sections were published
   on time (the compliance dashboard shows it), what faculty and students
   said, and what IT spent. Then decide whether to add single sign-on, LTI
   and more departments.

## Offices to involve

- [ ] **IT security office**: security review, data classification, and
      where logs go. Hand them [security.md](security.md).
- [ ] **Central IT**: the server or cloud account, web address, HTTPS
      certificate, backups, and later single sign-on and the LMS link.
- [ ] **Registrar and the SIS team**: read-only views of the schedule (or,
      if that isn't possible, a nightly export), which terms to load, and
      what students call a section ID.
- [ ] **Accessibility office**: review the
      [draft conformance report](accessibility.md) and do the manual checks.
- [ ] **Legal, contracts or purchasing**: the review your institution
      requires for new software, even free software, and the records
      retention period for published syllabi.
- [ ] **Faculty senate and the provost's office**: the syllabus template,
      required sections, approved policy wording, and whether syllabi need
      review before publishing.

If your institution decides to use Syllabrary, please
[tell the project](https://github.com/mrothlis/syllabrary/issues/new?template=adopting.yml):
it helps decide what to test next.
