# Releases, versions and the release image

How Syllabrary versions are numbered and published, how long each one gets
fixes, and how to check that the container image you run is the one the
project built. For running updates on your server, see
[Running Syllabrary: environments, updates and patches](operations.md).

## Contents

1. [Version numbers](#version-numbers)
2. [How often releases come out](#how-often-releases-come-out)
3. [What each release includes](#what-each-release-includes)
4. [The release image](#the-release-image)
5. [Check an image before you run it](#check-an-image-before-you-run-it)
6. [How long a version gets fixes](#how-long-a-version-gets-fixes)
7. [What "alpha" means here](#what-alpha-means-here)

## Version numbers

Versions follow [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.

| Change | Example | What it means for you |
|---|---|---|
| Patch | 1.2.0 to 1.2.1 | Bug and security fixes only. No new settings to set, no steps by hand. Safe to install any time. |
| Minor | 1.2 to 1.3 | New features. May add database changes (applied by the update) and new optional settings. The release notes list anything you must do. |
| Major | 1.x to 2.0 | Something that worked before may need a change on your side. The release notes say exactly what. |

Before 1.0, versions carry a label: `0.9.0-alpha`, then `-beta`, then
`-rc` (release candidate). See [What "alpha" means here](#what-alpha-means-here).

## How often releases come out

- **Security fixes**: as soon as they are ready (see
  [SECURITY.md](../SECURITY.md#supported-versions) for the aims).
- **Operating system fixes in the image**: every week, without a new
  version number ([The release image](#the-release-image)).
- **Features**: a minor release roughly once a term, timed so that colleges
  can install it **between terms**, not in the first weeks of classes.
- **Never** a forced update: nothing changes on your server until you (or
  the weekly patch job you turned on) run the update.

## What each release includes

Every release on the GitHub **Releases** page has:

- the release notes, copied from [CHANGELOG.md](../CHANGELOG.md), including
  "Upgrading" steps when there are any;
- `syllabrary-vX.Y.Z-image.spdx.json`: the software bill of materials
  (SBOM) of the whole container image (operating system packages and
  Python packages), in SPDX format;
- `syllabrary-vX.Y.Z-sbom.cdx.json`: the SBOM of the Python packages, in
  CycloneDX format;
- `syllabrary-image.txt`: the exact image name and digest the release
  published (updated each week by the rebuild).

## The release image

Each release is published as a container image:

```text
ghcr.io/mrothlis/syllabrary:VERSION
```

It is built by GitHub Actions ([.github/workflows/release.yml](https://github.com/mrothlis/syllabrary/blob/main/.github/workflows/release.yml))
from the tagged code, never on anyone's own computer, and is published only
after it:

1. starts and passes the container smoke test (plain Docker, the way Google
   Cloud Run, Azure Container Apps and AWS ECS run it, with a read-only
   filesystem, and as a random non-root user), against a real PostgreSQL;
2. passes a vulnerability scan (Grype) with **no high or critical problem
   that already has a fix**, in the operating system or Python packages.

Then it is **signed** with [Sigstore](https://www.sigstore.dev/) cosign
(keyless: the signature is tied to the project's GitHub Actions workflow and
recorded in Sigstore's public transparency log) and given a **build
provenance** attestation (which workflow and commit built it). Scan results
appear on the repository's **Security** tab.

**Tags.**

| Tag | Points to | Use it when |
|---|---|---|
| `0.9.1` (the version) | That version's newest weekly build | You want that version and its OS fixes. `syllabrary.sh` uses this. |
| `0.9.1-20261214` (version and build date) | One build, never changes | You must pin an exact build (for a change ticket, say). |
| `0.9` (major.minor) | The newest patch of 0.9, newest build | Final releases only (not alpha or beta). |
| `latest` | The newest final release | Final releases only. Not recommended for production: pin a version. |

**Weekly rebuild.** Every Monday the newest release is rebuilt from the same
code with the newest base image and operating system packages, tested and
scanned the same way, and pushed under its version tag (and a new dated
tag). On a Docker Compose install, `syllabrary.sh update --patches-only`
(which `schedule-jobs` can run every Sunday for you) installs it, backing up
first and going back to the previous build if the smoke test fails. If the
scan finds a fixable high or critical problem in a Python package, the
rebuild fails instead of publishing, and the maintainers release a fix.

**What's in it.** The PostgreSQL driver. The SQL Server, MySQL and Oracle
drivers are not in the published image: with `DATABASE_DRIVERS` set,
`syllabrary.sh` builds the image on your server instead. It is built for
64-bit Intel and AMD servers (`linux/amd64`) only so far.

## Check an image before you run it

You don't have to, but your security office may want to. With
[cosign](https://docs.sigstore.dev/cosign/system_config/installation/)
installed:

```sh
cosign verify ghcr.io/mrothlis/syllabrary:0.9.1 \
  --certificate-identity-regexp '^https://github.com/mrothlis/Syllabrary/\.github/workflows/release\.yml@refs/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

**You should see** `Verification for ghcr.io/mrothlis/syllabrary:0.9.1 --`
and a list of checks that passed. Or, with the GitHub CLI:

```sh
gh attestation verify oci://ghcr.io/mrothlis/syllabrary:0.9.1 --repo mrothlis/Syllabrary
```

To scan it yourself with your own tool, the SBOMs attached to the release
list everything inside.

## How long a version gets fixes

See [SECURITY.md, Supported versions](../SECURITY.md#supported-versions)
for the table. In short: during the alpha and beta, the newest release gets
fixes and weekly rebuilds. From 1.0 on, the newest minor release and the
one before it get security fixes, so a college can stay on one minor
release for a whole term.

The framework underneath, Django 5.2, is a long-term-support release with
security fixes from the Django project into April 2028. Python 3.12, used in
the image, gets security fixes into October 2028. Moving to the next Django
or Python version is a planned minor release, announced in advance.

## What "alpha" means here

Alpha means: the features work and are tested, but they have not yet been
run for a full term by a college in production, and some parts have not
been tried against real systems. Settings and database changes are still
handled by the update (you won't lose data), but a minor release may still
change how something works. The honest list of what is untested is in
[For IT leaders](for-it-leaders.md#what-is-still-alpha-or-untested).
