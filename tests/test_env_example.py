"""Every setting the code reads is listed in .env.example.

.env.example is where administrators look for settings, and the settings
reference in docs/admin-reference.md is built from the same list. This test
finds the environment variable names the code reads and fails if one is
missing from .env.example (as a setting or a commented-out example).
"""

import re
from pathlib import Path

from config.sso import DEFAULT_ATTRIBUTES

ROOT = Path(__file__).resolve().parent.parent

# Names the code reads that are not settings for an administrator.
IGNORE = {
    "DJANGO_SETTINGS_MODULE",  # set by manage.py and wsgi.py
}

PY_PATTERNS = [
    # os.environ.get("X"), os.environ["X"], os.getenv("X")
    r"os\.environ(?:\.get)?\s*[\(\[]\s*\"([A-Z][A-Z0-9_]+)\"",
    r"os\.getenv\(\s*\"([A-Z][A-Z0-9_]+)\"",
    # env_bool("X"), env_list("X") in config/settings.py
    r"\benv_(?:bool|list|int)\(\s*\"([A-Z][A-Z0-9_]+)\"",
    # env.get("X"), env["X"], _list(env, "X"), _bool(env, "X") in config/sso.py
    r"\benv(?:\.get\(|\[)\s*\"([A-Z][A-Z0-9_]+)\"",
    r"\b_(?:list|bool|date)\(\s*env\s*,\s*\"([A-Z][A-Z0-9_]+)\"",
]
# _value_or_file(env, "X") reads X and X_FILE.
VALUE_OR_FILE = r"\b_value_or_file\(\s*env\s*,\s*\"([A-Z][A-Z0-9_]+)\""
# ${NAME} and ${NAME:-default} in shell, Compose and Dockerfile lines.
SHELL_PATTERN = r"\$\{([A-Z][A-Z0-9_]+)(?::?[-?][^}]*)?\}"


def python_sources():
    for folder in ("config", "syllabrary", "integrations"):
        for path in (ROOT / folder).rglob("*.py"):
            parts = set(path.relative_to(ROOT).parts)
            if "tests" in parts or "migrations" in parts or path.name == "test_settings.py":
                continue
            yield path


def names_read_by_code():
    names = set()
    for path in python_sources():
        text = path.read_text(encoding="utf-8")
        for pattern in PY_PATTERNS:
            names.update(re.findall(pattern, text))
        for name in re.findall(VALUE_OR_FILE, text):
            names.update({name, f"{name}_FILE"})
    names.update(f"SSO_ATTR_{key.upper()}" for key in DEFAULT_ATTRIBUTES)
    for name in ("docker-compose.yml", "docker-entrypoint.sh", "Dockerfile"):
        names.update(re.findall(SHELL_PATTERN, (ROOT / name).read_text(encoding="utf-8")))
    return names - IGNORE


def names_in_env_example():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, flags=re.M))


def test_the_scan_finds_settings():
    # Guards against a pattern that silently stops matching.
    names = names_read_by_code()
    for expected in (
        "DJANGO_SECRET_KEY",
        "DATABASE_URL",
        "SSO_PROTOCOL",
        "SSO_OIDC_CLIENT_SECRET_FILE",
        "RUN_MIGRATIONS",
    ):
        assert expected in names


def test_every_setting_is_in_env_example():
    missing = sorted(names_read_by_code() - names_in_env_example())
    assert not missing, (
        "Add these settings to .env.example (commented out, with a one-line note) "
        "and to the settings reference in docs/admin-reference.md: " + ", ".join(missing)
    )


def test_every_setting_is_in_the_settings_reference():
    text = (ROOT / "docs" / "admin-reference.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"`([A-Z][A-Z0-9_]+)", text))
    # "X (or X_FILE)" rows document both.
    missing = sorted(
        name
        for name in names_read_by_code()
        if name not in documented and not (name.endswith("_FILE") and name[: -len("_FILE")] in documented)
    )
    assert not missing, "Add these settings to the settings reference in docs/admin-reference.md: " + ", ".join(missing)
