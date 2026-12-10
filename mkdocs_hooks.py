"""MkDocs hooks for the documentation website (see mkdocs.yml).

1. Links from a docs page to a file outside docs/ (such as ../CHANGELOG.md
   or ../sample_data) work on GitHub but not on the website, so they are
   turned into links to the file on GitHub.
2. The brand logo lives with the app's static files; it is added to the site
   as assets/brand/... when it exists, so the docs never keep a second copy.
"""

import posixpath
import re
from pathlib import Path

from mkdocs.structure.files import File

ROOT = Path(__file__).resolve().parent
BRAND = ROOT / "syllabrary" / "static" / "syllabrary" / "brand"

# [text](target) and [text](target "title"); not images of web addresses.
LINK = re.compile(r"(\]\()([^)\s]+)((?:\s+\"[^\"]*\")?\))")


def _github(config, path: str, kind: str) -> str:
    return f"{config['repo_url'].rstrip('/')}/{kind}/main/{path}"


def on_page_markdown(markdown, page, config, files):
    page_dir = posixpath.dirname(page.file.src_uri)

    def fix(match):
        target = match.group(2)
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
            return match.group(0)
        path, _, anchor = target.partition("#")
        resolved = posixpath.normpath(posixpath.join("docs", page_dir, path))
        if resolved.startswith("docs/"):
            return match.group(0)
        kind = "tree" if (ROOT / resolved).is_dir() else "blob"
        url = _github(config, resolved, kind) + (f"#{anchor}" if anchor else "")
        return match.group(1) + url + match.group(3)

    return LINK.sub(fix, markdown)


def on_files(files, config):
    if BRAND.is_dir():
        for path in sorted(BRAND.iterdir()):
            if path.is_file():
                files.append(File.generated(config, f"assets/brand/{path.name}", abs_src_path=str(path)))
    return files
