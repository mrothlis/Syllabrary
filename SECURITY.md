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

Syllabrary is in **alpha** (0.9.x). During the alpha and beta, only the
newest release gets fixes. From 1.0 on, the newest minor release and the
one before it get security fixes, so you can wait for a quiet time in the
term to move to a new minor release.

| Version | Security fixes | Weekly rebuilt image (OS fixes) |
|---|---|---|
| Newest 0.9.x alpha or beta release | Yes | Yes |
| Older 0.9.x releases | No: update to the newest | No |
| `main` branch | Yes (fixed there first) | No published image |
| 1.0 and later (planned, not released yet) | Newest minor and the one before | Newest minor and the one before (the weekly rebuild will be extended to cover both) |

**How fast.** A fix for a critical or high problem is released as soon as
it is ready, aiming for 7 days from when the maintainers confirm it; medium
and low problems go in the next release. A new version of a dependency
(Django, a Python package or the base image) with a security fix is taken
through Dependabot within a week for critical and high problems. The
operating system packages in the published image are refreshed every week
without a new version (see [docs/releases.md](docs/releases.md)).

These are aims of a small, volunteer project, not a contract (there is no
paid support; see [SUPPORT.md](SUPPORT.md)). If the maintainers can't meet
one, they say so in the advisory.

To hear about fixes, **Watch** the repository on GitHub, choose **Custom**,
and tick **Releases** and **Security alerts**. Upgrade with the update
steps in your [install guide](docs/INSTALL.md); `syllabrary.sh update`
backs up, updates, checks the site and rolls back by itself if the update
fails. Published advisories are listed under the repository's **Security**
tab, **Advisories**.

## How Syllabrary is kept secure

See [docs/security.md](docs/security.md): what it stores, who can do what,
security headers, the audit trail, backups, dependencies, the container,
privacy and data protection, and answers for security questionnaires such as
the HECVAT.
