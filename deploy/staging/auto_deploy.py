"""Deploy the exact public V6 branch tip after both validation workflows pass."""

import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path("/opt/pharmagent-v6-test/staging")
REPOSITORY = "OMKAR-G-7/Agentic-AI-Pharma-System"
API = f"https://api.github.com/repos/{REPOSITORY}"
BRANCH = "v6-system-redesign"
WORKFLOWS = ("v6-regression.yml", "v6-browser.yml")


def read_github(path):
    request = Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PharmAgent-V6-Staging",
    })
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def successful_workflow(workflow, revision):
    query = urlencode({"branch": BRANCH, "head_sha": revision, "per_page": 1})
    runs = read_github(f"/actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
    if not runs:
        return None
    run = runs[0]
    repository = run.get("head_repository") or {}
    if (run["head_sha"] == revision and run["head_branch"] == BRANCH
            and repository.get("full_name") == REPOSITORY
            and run["event"] in {"push", "workflow_dispatch"}
            and run["status"] == "completed" and run["conclusion"] == "success"):
        return run["id"]
    return None


def report(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def main():
    branch = read_github(f"/branches/{BRANCH}")
    revision = branch["commit"]["sha"]
    if branch["name"] != BRANCH or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise RuntimeError("GitHub returned unexpected staging branch metadata.")

    active = ROOT / "active" / ".attempt"
    if active.exists() and active.read_text(encoding="utf-8").partition(".")[0] == revision:
        return 0
    attempt = ROOT / "automatic-attempts" / revision
    if attempt.exists():
        report("staging_automatic_deploy_already_attempted", version=revision)
        return 0

    evidence = {}
    for workflow in WORKFLOWS:
        run_id = successful_workflow(workflow, revision)
        if run_id is None:
            report("staging_waiting_for_validation", version=revision, workflow=workflow)
            return 0
        evidence[workflow] = run_id

    try:
        with attempt.open("x", encoding="utf-8") as destination:
            json.dump(evidence, destination)
    except FileExistsError:
        return 0
    report("staging_validated_revision", version=revision, workflows=evidence)
    result = subprocess.run([ROOT / "bin" / "deploy.sh", revision], check=False)
    if result.returncode == 75:
        attempt.unlink()
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
