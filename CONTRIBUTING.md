# Contributing

Thanks for helping. Syllabrary aims to stay small enough for an IT team
to install and maintain. Everyone taking part agrees to the
[code of conduct](CODE_OF_CONDUCT.md). How decisions are made is in
[GOVERNANCE.md](GOVERNANCE.md); where to ask questions is in
[SUPPORT.md](SUPPORT.md).

## Ways to help

You don't need to write code to help:

- **Try it and tell us what was hard.** An install step that didn't work, a
  page that confused faculty, a setting you couldn't find: open an issue
  with the **Install help** or **Bug report** form.
- **Tell us you are evaluating or using it.** The **We're evaluating / using
  Syllabrary** form helps the project know which systems to test next.
- **Improve the documentation.** Every page has an edit link on the docs
  website, and fixes to wording are welcome.
- **Test with your systems.** Reports from a real LMS, identity provider,
  database or cloud account are especially valuable; see the "Tested" column
  in the [README](README.md#works-with-your-systems).

### Finding something to work on

Issues are labeled so you can find a place to start:

| Label | Means |
|---|---|
| `good first issue` | Small and well described; a good first contribution. Start here. |
| `help wanted` | The maintainers would welcome a pull request. |
| `bug` | Something doesn't work as documented. |
| `enhancement` | A new feature or an improvement. |
| `documentation` | Docs only. |
| `accessibility` | WCAG or assistive-technology problems. These are treated as bugs. |
| `question` | Install help, evaluation notes and other questions. |
| `dependencies` | Dependency updates, mostly from Dependabot. |

Report security vulnerabilities privately, never in an issue
([SECURITY.md](SECURITY.md)).

Comment on an issue to say you are working on it, so two people don't do the
same work.

**Discuss big changes first.** For a new feature, a new dependency, a change
to the data model or anything that touches several parts of the app, open an
issue (or comment on an existing one) and agree on the approach before you
open a pull request. Small fixes and documentation changes can go straight
to a pull request.

## Development setup

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DJANGO_DEBUG=true            # uses SQLite and a dev secret key
export SIS_CSV_DIR=sample_data      # the fictional sample schedule
python manage.py migrate
python manage.py load_starter_template
python manage.py sync_sis           # loads sample_data/
python manage.py createsuperuser
python manage.py runserver
```

Run the tests with `python -m pytest`. How the code is organized is in
[docs/architecture.md](docs/architecture.md).

## Before you open a pull request

CI runs these on every pull request; run them first to save a round trip:

```sh
ruff format .                 # format the code
ruff check .                  # lint (add --fix for the automatic fixes)
python -m pytest --cov        # tests; fails if coverage drops below 85%
DJANGO_DEBUG=true python manage.py makemigrations --check --dry-run
pip-audit -r requirements-lock.txt --require-hashes --disable-pip
```

The browser checks (accessibility and the Content Security Policy) are in
[tests/browser](tests/browser/README.md). Scripts must be files under
`syllabrary/static/`, never inline `<script>` blocks or `onclick=`
attributes, or the security policy blocks them; a test enforces this.

Add a line to the "Unreleased" part of [CHANGELOG.md](CHANGELOG.md) for
anything an administrator or user would notice.

## Updating dependencies

`requirements.txt` says which packages Syllabrary needs (with version
ranges). `requirements-lock.txt` pins the exact version and checksum of
every package, including indirect ones; the Docker image and CI install
from it. Dependabot opens pull requests for updates. To change it by hand,
edit `requirements.txt` and regenerate the lock with
[uv](https://docs.astral.sh/uv/):

```sh
uv pip compile --universal --python-version 3.10 --generate-hashes requirements.txt -o requirements-lock.txt
# to move every package to its newest allowed version, add --upgrade
```

The lock is a universal lock compiled from Python 3.10 up, so it also covers
Python 3.10 (Ubuntu 22.04, used by the Linux service install) up to the
3.12 in the Docker image; CI tests on both and checks the lock with the same command.

New dependencies need a good reason: each one is something IT staff may
have to review.

## Documentation

The documentation is the Markdown in `docs/`, readable on GitHub and also
published as a website with [MkDocs](https://www.mkdocs.org/) and the
Material theme (`mkdocs.yml`). To preview the website while you write:

```sh
pip install -r requirements-docs.txt
mkdocs serve            # then open http://127.0.0.1:8000
mkdocs build --strict   # what CI runs: fails on broken links
```

A new page must also be added to `nav:` in `mkdocs.yml`. Write for readers
with little systems experience: plain words, full sentences, every step
spelled out, and a link to the [glossary](docs/glossary.md) for technical
terms. Screenshots need alt text.

**Publishing the website (maintainers, once).** The `Docs` workflow builds
the site on every pull request and publishes it on every push to `main`.
Publishing needs GitHub Pages turned on once: in the repository, open
**Settings, Pages**, and under **Build and deployment, Source** choose
**GitHub Actions**. Until then the publish step is skipped and the build
still runs. (It is controlled by the repository variable `DOCS_PAGES_ENABLED`:
set it to `true` under **Settings, Secrets and variables, Actions,
Variables** after turning Pages on.)

## Releases

Versions follow [Semantic Versioning](https://semver.org/); the support
policy is in [SECURITY.md](SECURITY.md#supported-versions) and
[docs/releases.md](docs/releases.md). To release:

1. Move the "Unreleased" notes in CHANGELOG.md under a heading for the new
   version (`## [0.9.1-alpha] - 2027-01-05`), with an "Upgrading" part if
   administrators must do anything. Add the version's compare link at the
   bottom.
2. Set `version` in `pyproject.toml` (for example `0.9.1a0`). Merge.
3. Tag the merge commit and push the tag:
   `git tag v0.9.1-alpha && git push origin v0.9.1-alpha`.

The tag starts `.github/workflows/release.yml`, which builds the image,
runs the container smoke test, scans it, publishes it to
`ghcr.io/<owner>/syllabrary`, signs it, records its build provenance,
creates the GitHub release from the changelog section (marked as a
pre-release when the version has a `-` label), and attaches the SBOMs and
image digest. Nothing is uploaded by hand. If the scan fails, fix the
dependency (usually a Dependabot pull request), then delete and re-push the
tag, or run the workflow by hand from the **Actions** tab naming the tag.

**First release only:** GitHub makes a new container package private. Open
the package (the repository's **Packages** list, then **syllabrary**),
**Package settings**, **Change visibility**, **Public**, so installs can
download it without signing in.

Every Monday the workflow rebuilds the newest release with the newest
operating system packages and pushes it under the same version tag (plus a
dated tag), so installs get OS fixes without a new version. A failed Monday
run (usually a newly published vulnerability with a fix) needs a release.

## Security

Report vulnerabilities privately; see [SECURITY.md](SECURITY.md). Never put
secrets, real student or employee data, or production database copies in
the repository, issues or test fixtures.

## Ground rules

- **Accessibility is a requirement.** Pages must meet WCAG 2.1 AA: real labels,
  headings in order, keyboard access, visible focus, 4.5:1 text contrast.
  Prefer server-rendered HTML; add JavaScript only to enhance.
- **No institution-specific code in core.** Put it in an admin setting or an adapter.
- **No real student or employee data** in issues, tests, fixtures or screenshots.
- **Keep the install guides in step.** The after-install steps appear in both
  `docs/install/linux-docker.md` (Parts 7 to 13) and `docs/install/set-up.md`.
  A change to one usually belongs in the other. A new setting goes in
  `.env.example` and the settings table in `docs/admin-reference.md`.
- Work on a branch and open a pull request. CI must pass.

By contributing you agree your contribution is licensed under the MIT License.
