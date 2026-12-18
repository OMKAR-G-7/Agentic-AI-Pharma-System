# V6 private staging on AWS

The staging application runs on `i-07624019105d50405` in `ap-southeast-2`. It uses `/opt/pharmagent-v6-test/staging` for releases, dependencies and state. The development checkout, development virtual environment and original project have separate paths. The application listens at `127.0.0.1:8766`, and the local Ollama service listens at `127.0.0.1:11434`.

## Host setup

Use the existing AWS Systems Manager access and a verified checkout of the V6 branch. Install the staging service from the reviewed checkout. The installer accepts the root-owned Python 3.14 and UV binaries prepared under the isolated tools directory. The Ubuntu runtime also needs Git, curl, systemd and DejaVu fonts. The launcher uses the isolated Tesseract binary at `/opt/pharmagent-v6-test/tools/ocr/bin/tesseract` for English text extraction.

```bash
sudo bash deploy/staging/install-tools.sh
sudo bash deploy/staging/install.sh \
  /opt/pharmagent-v6-test/tools/python/cpython-3.14.11-linux-x86_64-gnu/bin/python3.14 \
  /opt/pharmagent-v6-test/tools/bin/uv
```

The tools installer also accepts individual phases such as `runtime`, `ocr`, `whisper`, `browser` and `ollama`. The application installer creates the unprivileged `pharmagent-v6` system account and the `pharmagent-v6-staging.service` unit. The unit starts one FastAPI process with its existing in-process background workers. It starts after `pharmagent-v6-ollama.service` and can serve manual shopping when local inference is unavailable. Faster Whisper uses CPU int8 and reads the prepared `base` cache from `/opt/pharmagent-v6-test/tools/whisper_models`.

The installer generates a session signing secret in `/opt/pharmagent-v6-test/staging/staging.env`, accessible to root. This file also contains Razorpay placeholders. Configure authorized test keys in the file for a live Razorpay test checkout and restart the service. Systemd passes the settings to the staging process. Avoid putting secret values in Systems Manager commands, shell history or journal output. Staging uses simulated inventory, and the launcher disables SMTP and notification sending.

## Deploy and verify

After successful validation, pass the full current `v6-system-redesign` commit SHA through the approved Systems Manager command path. The deployment fetches that exact branch, installs its locked dependencies, verifies the dependencies and activates a fresh application directory. The first deployment initializes a synthetic catalogue. Subsequent deployments copy staging state after stopping the service. The activation requires success from the readiness probe for the requested revision.

```bash
sudo /opt/pharmagent-v6-test/staging/bin/deploy.sh "$revision"
curl -fsS http://127.0.0.1:8766/health/ready
sudo systemctl status pharmagent-v6-staging.service
sudo journalctl -u pharmagent-v6-staging.service --since '15 minutes ago' --no-pager
```

The readiness response includes the Git revision and reflects the readiness of SQLite and essential workers. Detailed worker state is available in the authenticated admin view. Deployment events include the revision and an attempt identifier. Application and worker output goes to the staging unit journal. The local Ollama journal is available through `journalctl -u pharmagent-v6-ollama.service`.

## Private access

Authorized operators can use AWS Session Manager port forwarding from a device with the AWS CLI and Session Manager plugin. Open `http://127.0.0.1:8766` while the session is running.

```bash
aws ssm start-session --region ap-southeast-2 \
  --target i-07624019105d50405 \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8766"],"localPortNumber":["8766"]}'
```

Staging seeds the synthetic catalogue. To provision the first administrator, run the interactive setup in a private Systems Manager shell with access to the instance service account. The password prompt is hidden. Sign in with the administrator email at `/admin/login`.

```bash
cd /opt/pharmagent-v6-test/staging/active
sudo -u pharmagent-v6 ./.venv/bin/python -m app.create_admin
```

## State, backups and rollback

`active` is the stable path used by the application and its stored document references. Each activation copies current staging state into the candidate directory. The SQLite backup API produces separate, integrity-checked copies of the application and conversation databases under `staging/backups/<attempt>`. The previous application directory and its data move to `staging/releases/<attempt>`.

If candidate startup or readiness fails, the deployment stops it, archives its state and returns the previous release to `active`. The activation exits nonzero even after a successful automatic rollback. For an operator-initiated rollback, use the full SHA of a previous V6 commit. This starts the previous code on a copy of current staging state and requires the same readiness check. An incompatible rollback returns to the active release. Review any compatibility details in the migration report before attempting an older revision.

```bash
sudo /opt/pharmagent-v6-test/staging/bin/deploy.sh --rollback "$previous_revision"
```

For a database recovery exercise, restore a verified snapshot to a disposable copy and run `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. Restoring a snapshot to the active service changes application state to the snapshot time and needs explicit owner approval. The deployment preserves archived staging state and backups for operator review.

## GitHub Actions integration

The host-side `pharmagent-v6-staging-deploy.timer` polls the public repository about every five minutes. It requires successful completed runs of both `v6-regression.yml` and `v6-browser.yml` for the exact current `v6-system-redesign` commit. GitHub API failures leave the current staging release active. No GitHub or AWS credential is needed for this path.

Enable the timer after the first private staging rollout is ready and verified. The underlying systemd service records the validation run IDs before starting an automatic deployment. A failed rollout restores the previous release, and an operator can retry the failed revision manually through Systems Manager. Pause the timer before a deliberate rollback if the branch tip should stay undeployed.

```bash
sudo systemctl enable --now pharmagent-v6-staging-deploy.timer
sudo systemctl status pharmagent-v6-staging-deploy.timer
sudo journalctl -u pharmagent-v6-staging-deploy.service --no-pager
```

The separate GitHub-to-AWS deployment path requires an approved OIDC role and custom Systems Manager document. Its staging job can call the pinned `PharmAgentV6StagingDeploy` document in `deploy/staging/ssm-document.json`. The job is gated by the repository variable `PHARMAGENT_V6_STAGING_ROLE_ARN`. Before enabling that path, verify these controls and pause the host-side timer.

- Restrict the GitHub `pharmagent-v6-staging` environment to `v6-system-redesign`. The AWS trust policy checks the exact repository and environment subject and the `sts.amazonaws.com` audience.
- Scope `ssm:SendCommand` to the single EC2 instance and custom document. The workflow also needs `ssm:GetCommandInvocation` to report deployment status. The fixed document only invokes the installed release script with a validated revision.
- Publish the reviewed document as version 1 before enabling the repository variable. The workflow pins that version. Installation of revised host scripts or document versions is a separate operator action.

The GitHub job uses short-lived OIDC credentials and a GitHub-hosted runner. It reports the Systems Manager command ID and final execution status. Detailed service logs are available on the instance.
