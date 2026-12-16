"""What the server's update job last found and did, for the Site check page and emails.

``syllabrary.sh update --auto`` (run every Sunday by ``schedule-jobs``) tells
Syllabrary what happened through ``manage.py record_update``. Other install
types can run that command from their own update process too.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from . import mail
from .brand import PROJECT_URL
from .models import Heartbeat

RESULTS = {
    "installed": "Installed a new version",
    "patched": "Installed security patches",
    "current": "Already up to date",
    "held": "A newer version needs a person",
    "rolled-back": "An update failed and was undone",
    "failed": "An update failed",
    "off": "Automatic updates are off",
}
MODES = {
    "all": "security patches, fix releases and feature releases",
    "fixes": "security patches and fix releases",
    "security": "security patches only",
    "off": "off",
}
# Results that are emailed to administrators (current and off are not news).
EMAILED = {"installed", "patched", "held", "rolled-back", "failed"}


@dataclass
class UpdateReport:
    result: str
    current: str = ""  # the version running after the job
    previous: str = ""  # the version before it
    newest: str = ""  # the newest release the job saw
    mode: str = ""
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.result not in ("rolled-back", "failed")

    @property
    def headline(self) -> str:
        return RESULTS.get(self.result, self.result)

    def sentence(self) -> str:
        """One plain sentence about what happened."""
        r = self.result
        if r == "installed":
            text = f"Updated from {self.previous} to {self.current}, and every check passed."
        elif r == "patched":
            text = f"Installed the newest security patches of {self.current}, and every check passed."
        elif r == "current":
            text = f"{self.current} is the newest version allowed, with its newest security patches."
        elif r == "held":
            text = f"{self.current} is running."
        elif r == "rolled-back":
            text = (
                f"The update from {self.previous} to {self.current} didn't pass its checks, so the server put "
                f"{self.previous} and its data back by itself. Nothing was lost."
            )
        elif r == "failed":
            text = f"The update job on {self.previous} failed. Look at the server: sudo ./syllabrary.sh check"
        else:
            text = f"{self.current} is running; automatic updates are off."
        if self.note:
            text += " " + self.note
        return text


def save(report: UpdateReport) -> None:
    # Heartbeat.beat keeps only 500 characters, and a cut in the middle of a JSON
    # string would make the whole report unreadable: shorten the note until it fits.
    data = asdict(report)
    while len(json.dumps(data)) > 500 and data["note"]:
        data["note"] = data["note"][:-50].rstrip()
    Heartbeat.beat(Heartbeat.UPDATE, ok=report.ok, detail=json.dumps(data))


def last() -> tuple[UpdateReport, Heartbeat] | None:
    beat = Heartbeat.get(Heartbeat.UPDATE)
    if beat is None:
        return None
    try:
        data = json.loads(beat.detail or "{}")
        report = UpdateReport(**{k: str(v) for k, v in data.items() if k in UpdateReport.__dataclass_fields__})
    except (ValueError, TypeError):
        report = UpdateReport(result="failed" if not beat.ok else "current", note=beat.detail)
    return report, beat


def email(report: UpdateReport, previous: UpdateReport | None = None) -> bool:
    """Email administrators about this run, if it is news. Returns True if sent.

    A held release is emailed once, not every week while it waits."""
    if report.result not in EMAILED:
        return False
    if report.result == "held" and previous is not None and previous.result == "held" and previous.note == report.note:
        return False
    site = mail.site_url()
    lines = [
        report.sentence(),
        "",
        f"Automatic updates are set to: {MODES.get(report.mode, report.mode)} (AUTO_UPDATES in .env).",
    ]
    if report.newest:
        lines.append(f"Newest release: {report.newest}.")
    if site:
        from django.urls import reverse

        lines += ["", f"Site check: {site}{reverse('syllabrary:site_check')}#check-updates"]
    lines += ["", f"Release notes: {PROJECT_URL}/releases"]
    if report.result == "installed":
        lines.append("To undo this update: sudo ./syllabrary.sh rollback")
    return mail.send(mail.alert_recipients(), f"Update report: {report.headline}", "\n".join(lines))
