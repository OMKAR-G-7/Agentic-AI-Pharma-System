import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import auto_deploy


REVISION = "a" * 40


class AutomaticDeploymentTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.root = Path(workspace)
        (self.root / "automatic-attempts").mkdir()
        self.marker = self.root / "automatic-attempts" / REVISION
        self.enterContext(patch.object(auto_deploy, "ROOT", self.root))
        self.enterContext(patch.object(auto_deploy, "report"))
        self.github = self.enterContext(patch.object(auto_deploy, "read_github"))
        self.deploy = self.enterContext(patch.object(auto_deploy.subprocess, "run"))
        self.deploy.return_value = CompletedProcess([], 0)

    def workflow(self, **fields):
        return {
            "head_sha": REVISION,
            "head_branch": auto_deploy.BRANCH,
            "head_repository": {"full_name": auto_deploy.REPOSITORY},
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "id": 15,
            **fields,
        }

    def github_results(self, regression, browser):
        self.github.side_effect = [
            {"name": auto_deploy.BRANCH, "commit": {"sha": REVISION}},
            {"workflow_runs": regression},
            {"workflow_runs": browser},
        ]

    def test_deploys_exact_revision_once_after_both_workflows_pass(self):
        self.github_results([self.workflow()], [self.workflow(id=16)])

        self.assertEqual(auto_deploy.main(), 0)
        self.deploy.assert_called_once_with([self.root / "bin" / "deploy.sh", REVISION], check=False)
        self.assertEqual(json.loads(self.marker.read_text()), {"v6-regression.yml": 15, "v6-browser.yml": 16})
        for call in self.github.call_args_list[1:]:
            self.assertEqual(parse_qs(urlsplit(call.args[0]).query), {
                "branch": [auto_deploy.BRANCH], "head_sha": [REVISION], "per_page": ["1"],
            })

        self.github_results([self.workflow()], [self.workflow(id=16)])
        self.assertEqual(auto_deploy.main(), 0)
        self.deploy.assert_called_once()

    def test_rejects_missing_stale_failed_queued_or_other_repository_runs(self):
        unsafe_runs = (
            [],
            [self.workflow(head_sha="b" * 40)],
            [self.workflow(conclusion="failure"), self.workflow()],
            [self.workflow(status="queued", conclusion=None)],
            [self.workflow(head_repository={"full_name": "fork/project"})],
            [self.workflow(head_repository=None)],
            [self.workflow(event="pull_request")],
        )
        for browser in unsafe_runs:
            with self.subTest(browser=browser):
                self.github_results([self.workflow()], browser)
                self.assertEqual(auto_deploy.main(), 0)
                self.deploy.assert_not_called()
                self.assertFalse(self.marker.exists())

    def test_deployment_contention_can_retry(self):
        self.github_results([self.workflow()], [self.workflow()])
        self.deploy.return_value = CompletedProcess([], 75)

        self.assertEqual(auto_deploy.main(), 75)
        self.assertFalse(self.marker.exists())
