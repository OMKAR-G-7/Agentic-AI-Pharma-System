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
