# PharmAgent V6 final verification

Academic demonstration readiness and real-world pharmaceutical operations require separate review. This checklist records evidence for the academic staging application.

| Workflow or failure | Required evidence | Status |
| --- | --- | --- |
| Manual shopping | Chromium reached checkout after prescription review, verified a signed simulated payment, loaded tracking and downloaded a PDF invoice. | Passed using a simulated gateway |
| Chat shopping | Chromium edited the shared cart, selected and confirmed a saved address, completed signed simulated payment, and resumed the order in chat. | Passed using a simulated gateway |
| Voice shopping | AWS CPU Whisper decoded a synthetic utterance. Real API requests confirmed the exact product and quantity, updated the cart, confirmed the address and rendered the payment page. | Passed through payment handoff |
| Pharmacist | Chromium registered a pharmacist, approved the account as administrator, ran local Tesseract OCR, reviewed the prescription and verified checkout eligibility. | Passed |
| Administrator | Browser checks covered analytics, recovery, restocking diagnostics, worker health, backups and traces. Isolated tests covered inventory, orders, reconciliation and refund lifecycle. | Passed at browser and service layers |
| Provider-backed payment | The owner will add authorized Razorpay test credentials later. | Deferred |
| Model outage and stock | Isolated tests covered Ollama unavailable, unsupported and ambiguous products, insufficient stock and controlled recovery. A misheard synthetic voice request also left the cart unchanged. | Passed |
| Concurrency and failures | Isolated tests covered duplicate callbacks, invalid signatures, cart and order contention, database rollback and worker recovery. | Passed |
| Deployment | AWS accepted `4110095`, rejected a release that failed readiness, restored the prior release and verified the copied backups. | Passed for initial release and rollback |

See [V6 testing report](v6-testing-report.md) for evidence and [the staging deployment guide](v6-deployment-guide.md) for private access.
