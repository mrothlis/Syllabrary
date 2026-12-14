# Governance

Syllabrary is a small open-source project. This page says who makes
decisions, how, and how an institution can take part in running it. It will
change as more people and institutions join.

## Who maintains it

Maintainers can merge pull requests, publish releases, and handle security
reports and code of conduct reports.

| Maintainer | GitHub | Since |
|---|---|---|
| Repository owner | [mrothlis](https://github.com/mrothlis) | 2026 |

The project has a single maintainer today. That is a real risk for a college
deciding whether to adopt it, and the main reason this page explains how to
become a co-maintainer (below). The code is MIT-licensed, so an institution can
always keep running, and changing, its own copy.

## How decisions are made

- **Day-to-day changes** (bug fixes, documentation, small improvements) are
  made through pull requests. A maintainer reviews and merges them once CI
  passes and the change fits the project's [ground rules](CONTRIBUTING.md#ground-rules).
- **Bigger changes** (a new feature, a new dependency, a change to the data
  model, anything that changes what an administrator must do) start as an
  issue, so anyone affected can comment before code is written. The
  maintainers aim for agreement among the people who commented. If there is
  none, the maintainers decide and write down why in the issue.
- **Things the project won't do**: add institution-specific code to the core
  (it belongs in a setting or an adapter), store student records, or drop
  accessibility to ship a feature.
- **Security** decisions follow [SECURITY.md](SECURITY.md) and are discussed
  privately until a fix is released.

With more than one maintainer, a change to this page or to the project's
license needs the agreement of every maintainer.

## Becoming a co-maintainer

The project especially wants co-maintainers from colleges that run
Syllabrary, so that it is not dependent on one person and so that decisions
reflect real institutions. A person (individually, or on behalf of their
institution) can become a maintainer after they have:

1. contributed for a while: reviewed pull requests, answered issues,
   improved the documentation, or tested releases on their own systems; and
2. been invited by the existing maintainers, or asked and been agreed by
   them, in a public issue.

If your institution wants to help maintain Syllabrary, say so in the
**We're evaluating / using Syllabrary** issue form, or open an issue. An
institution can also contribute staff time without anyone becoming a maintainer:
testing releases against its LMS, identity provider or database is one of
the most useful things it can do.

A maintainer who is no longer active for a long period, or who asks to step
down, moves to an "emeritus" list here and loses merge and release rights.

## Releases

Releases follow [Semantic Versioning](https://semver.org/) and are tagged in
Git (`v0.9.0-alpha`, `v0.9.0`, `v1.0.0`…). What changed, and what an administrator must do
when upgrading, is in the [changelog](CHANGELOG.md). How a release is made
is in [CONTRIBUTING.md](CONTRIBUTING.md#releases).

## Name and logo

The code is under the [MIT License](LICENSE). The name "Syllabrary" and its
logo identify this project. You may use them to refer to the project and to
say that your site runs Syllabrary. If you publish a changed version, please
give it a different name, or make clear that it is modified, so people are
not confused about which is the original.

## Code of conduct

Everyone in the project's spaces follows the
[code of conduct](CODE_OF_CONDUCT.md). The maintainers enforce it.
