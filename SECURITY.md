# Security policy

## Reporting a vulnerability

Please **do not** open a public issue, pull request or discussion for a
security problem.

Report it privately through GitHub's private vulnerability reporting: open
the repository's **Security** tab, choose **Advisories**, then **Report a
vulnerability**. The report is a draft GitHub Security Advisory that only
you and the maintainers can see, and the whole conversation stays there.

Include what you found, how to reproduce it, which version or commit you
tested, and what an attacker could do with it. Please don't test against
an installation you don't run, and don't access, change or keep anyone
else's data.

## What happens next (coordinated disclosure)

1. **Within 5 business days** a maintainer acknowledges your report.
2. We confirm the problem, agree on how serious it is, and keep you updated
   in the advisory as the fix progresses.
3. We **aim to release a fix within 90 days** of your report, sooner for
   serious problems. If a fix needs longer, we agree a new date with you
   before the 90 days end.
4. The fix is released and the advisory is published as a **GitHub Security
   Advisory** on this repository, with a CVE identifier requested through
   GitHub where the problem warrants one. You are credited unless you prefer
   otherwise.

Please keep the details private until the advisory is published, or until
90 days have passed, whichever comes first.

If you run Syllabrary at an institution and suspect your own installation
was attacked or data was exposed, also follow your institution's incident
process (for example, tell your information security office straight away).

## Supported versions

Only the **latest minor release** (for example, 1.4.x once 1.4.0 is out)
receives security fixes, along with the `main` branch. Upgrade to the newest
release to get them; see the upgrade steps in the
[installation guide](docs/install/linux-docker.md). Published advisories are
listed under the repository's **Security** tab, **Advisories**.

## How Syllabrary is kept secure

See [docs/security.md](docs/security.md): what it stores, who can do what,
security headers, the audit trail, backups, dependencies, the container,
privacy and data protection, and answers for security questionnaires such as
the HECVAT.
