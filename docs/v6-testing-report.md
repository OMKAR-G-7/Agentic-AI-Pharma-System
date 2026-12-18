# PharmAgent V6 testing report

## Baseline

GitHub Actions run [50250364309](https://github.com/OMKAR-G-7/Agentic-AI-Pharma-System/actions/runs/50250364309) and AWS `/opt/pharmagent-v6-test/regression.log` both recorded **56 passed and 6 failed** at commit `9f022ca`.

| Failure | Cause investigated |
| --- | --- |
| Additional medicine | Assumed records and stock from an earlier demonstration database. |
| Advanced clarification | A missing catalogue fixture concealed issues with compact strengths and displayed choice validation. |
| Advanced recovery | Test attempted to create a reconciliation table already initialized by the app. |
| Chat continuation | An incomplete catalogue led an isolated test to the live model fallback. |
| Incomplete demo order | A standalone test expected a demo-only medicine without creating it. |
| Payment audit reconciliation | Application startup had omitted the `order_prescriptions` migration. |

## Test environments

- Local isolated runner uses Python 3.14.10 and 146 compatible distributions, including the CPU Torch wheel. Each module receives a temporary application tree and SQLite database. The Python bootstrap denies network calls and starts with a minimal environment.
- Live Ollama probes run independently with `python -m scripts.run_live_ollama --report live-ollama.json` on the host running the model.
- The regression workflow uploads the text log and summary JSON. Standalone interactive and network-dependent diagnostics are identified separately by the runner.

## Recorded results

| Check | Result and evidence |
| --- | --- |
| Cloud isolated suite | 65 modules passed, zero failed in 184 seconds. Python 3.14.10. |
| AWS isolated suite | 65 modules passed, zero failed for `4110095` on Python 3.14.11. SSM `e2734515-2512-4f97-b812-6ed1738566b3`. JSON and text evidence are under `/opt/pharmagent-v6-test/evidence/regression-4110095-jAPzS5MT`. |
| GitHub isolated workflow | Revision `4110095` passed dependency, syntax, isolated regression and catalogue JavaScript checks in [run 50253946018](https://github.com/OMKAR-G-7/Agentic-AI-Pharma-System/actions/runs/50253946018). |
| SQLite migration cases | Seven passed. The checks covered fresh startup, preserved historical records, version 2 upgrade, backup restore, concurrent initialization, rejection of a newer schema and rollback on a legacy conflict. |
| Historical backup copy | A database created by `9f022ca` with synthetic customer, inventory, order, payment, prescription and reconciliation rows upgraded on an SQLite backup copy. All recorded values were preserved and integrity and foreign-key checks passed. |
| AWS live Ollama | All three probes passed with `llama3.2:latest`. Structured intent took 11.768 seconds, and structured medicine extraction took 5.859 seconds. SSM `7e07bed8-2b31-41f9-b9d5-c40e48258aaa`. |
| AWS live voice | CPU Whisper transcribed a 4.09-second synthesized English WAV in 1.72 seconds. The real API confirmed the product and two units, updated the cart, confirmed the address and opened the payment view. SSM `48a48e97-2446-47e2-824e-d2ea0683c164` exercised the voice parser and handoff fix. |
| Initial private staging | The app started with 101 synthetic catalogue items. The readiness response identified revision `4110095`. A simulated failed rollout restored that exact release. SSM `831cd633-0602-46c6-a349-75e30873b6e1`, `c915b16c-814f-432e-8d52-c7cc17fb8078` and `8850a53e-0ab3-4d18-a9e8-453434f4d0e7`. |
