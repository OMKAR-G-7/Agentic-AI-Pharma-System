# PharmAgent V6 final verification

Academic demonstration readiness and real-world pharmaceutical operations require separate review. This checklist records evidence for the academic staging application.

| Workflow or failure | Required evidence | Status |
| --- | --- | --- |
| Manual shopping | Register, log in, select a product, validate prescription, save an address, pay, download an invoice and track the order. | In verification |
| Chat shopping | Clarify exact strength, edit the shared cart, confirm address and hand off to payment. | In verification |
| Voice shopping | Transcribe synthetic audio, confirm a catalogue match, update the cart and hand off to checkout. | In verification |
| Pharmacist | Register, obtain administrator approval, review a synthetic prescription and verify checkout eligibility. | In verification |
| Administrator | Inventory, orders, reconciliation, refunds, analytics, worker health, recovery and backups. | In verification |
| Provider-backed payment | Razorpay test-mode order, capture and duplicate- or invalid-callback handling. | Pending |
| Model outage and stock | Recover without Ollama, handle invalid and ambiguous requests and refuse insufficient stock. | In verification |
| Concurrency and failures | Concurrent cart or order updates, payment replay, transaction rollback and failed workers. | In verification |
| Deployment | Verify private staging restart, exact deployed version and rollback after a failed deployment. | Pending |
