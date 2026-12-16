"""The Deploy to Azure template (deploy/azure/azuredeploy.json) stays consistent.

It can't be deployed in CI (that needs an Azure subscription), so these checks
catch the mistakes that are easy to make by hand: a parameter or variable used
but not defined, and a default version that isn't this release."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "deploy" / "azure" / "azuredeploy.json"


def template():
    return json.loads(TEMPLATE.read_text(encoding="utf-8"))


def test_every_parameter_and_variable_used_is_defined():
    t = template()
    text = TEMPLATE.read_text(encoding="utf-8")
    used_params = set(re.findall(r"parameters\('([A-Za-z]+)'\)", text))
    used_vars = set(re.findall(r"variables\('([A-Za-z]+)'\)", text))
    assert used_params <= set(t["parameters"]), used_params - set(t["parameters"])
    assert used_vars <= set(t["variables"]), used_vars - set(t["variables"])
    assert set(t["parameters"]) - {"databasePassword", "secretKey"} <= used_params


def test_default_version_is_this_release():
    version = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    # pyproject's 0.9.1a0 is the release tag 0.9.1-alpha (b: beta, rc: rc).
    m = re.fullmatch(r"(\d+\.\d+\.\d+)(?:(a|b|rc)\d+)?", version)
    label = {"a": "-alpha", "b": "-beta", "rc": "-rc", None: ""}[m.group(2)]
    assert template()["parameters"]["syllabraryVersion"]["defaultValue"] == m.group(1) + label


def test_secrets_are_secure_parameters_and_never_outputs():
    t = template()
    for name in ("adminPassword", "emailPassword", "databasePassword", "secretKey"):
        assert t["parameters"][name]["type"] == "securestring"
    assert "Password" not in json.dumps(t["outputs"]) and "secret" not in json.dumps(t["outputs"]).lower()


def test_app_runs_the_published_image_with_a_health_probe():
    t = template()
    assert "ghcr.io/mrothlis/syllabrary:" in t["variables"]["image"]
    app = next(r for r in t["resources"] if r["type"] == "Microsoft.App/containerApps")
    container = app["properties"]["template"]["containers"][0]
    assert {p["httpGet"]["path"] for p in container["probes"]} == {"/healthz"}
    assert app["properties"]["configuration"]["ingress"]["allowInsecure"] is False
