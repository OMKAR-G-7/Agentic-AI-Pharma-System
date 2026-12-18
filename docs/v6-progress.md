# PharmAgent V6 progress

## Starting point

- GitHub branch `v6-system-redesign` and the existing AWS test checkout both resolved to `9f022ca8ce542f7a96078d23df9637812b81f804`.
- GitHub Actions run `50250364309` and the AWS regression log each recorded 56 passing modules and six failures.
- AWS SSM inspection verified Ubuntu 24.04, Python 3.14.11, UV 0.14.0, 165 installed distributions, Git, invoice fonts and the requested workspace paths. The original project directory was present. SSM command `e572ef57-36ac-479d-b2f9-4b7b6bc6ad55`.

| Task | Phase | Priority | Status | Implementation and files | Evidence and open work |
| --- | --- | --- | --- | --- | --- |
| V6-03 | 3 | High | Verified | Repair the six baseline failures, isolate tests and report their results. | Local, AWS and GitHub regression evidence in [V6 testing report](v6-testing-report.md). |
| V6-04 | 4 | High | Verified | Central versioned, transactional SQLite startup in `app/database` and `app/migrations`. | Seven migration tests passed. Historical copy, staging seed, backup and restore verified. |
| V6-05 | 5 | High | Verified with simulated payment | Add revocable customer sessions, login limits, money calculations and payment reconciliation. | Isolated replay, authorization, reconciliation and refund tests passed. |
| V6-06 | 6 | High | Browser checks | Existing Jinja views, working catalogue filters, verified purchase history and browser workflow. | Desktop, mobile, staff approval, OCR and simulated checkout flows recorded by Playwright. |
| V6-07 | 7 | High | Verified through payment handoff | Resolve ambiguity and follow-ups through the common cart, address and checkout services. | Separate AWS Ollama and live voice evidence. |
| V6-08 | 8 | High | Private staging verified | Existing EC2 host, release tooling, health and CI approval checks. | AWS deployment and rollback passed. The host timer uses both GitHub workflow results. |
| V6-09 | 9 | High | Owner review | Match evidence to the final verification matrix. | Authorized Razorpay credentials deferred by the owner. |

## Verified development commits

| Revision | Scope |
| --- | --- |
| `08b4367` | Versioned and transactional SQLite startup. |
| `ffefeeb` | Conversation regression repairs, catalogue safeguards and separated live tests. |
| `b160459` | Customer session revocation, payment reconciliation, integer-paise rounding and recovery. |
| `ad838ce` | Catalogue filters, links and Playwright workflow. |
| `4110095` | Private staging installer, readiness and initial verification documentation. |
| `d2190f9` | Automated staging deploy guard tied to two successful GitHub checks. |
| `7ed5fdc` | Fresh order smoke and empty regulatory evidence checks. |
| `4381455` | Live voice probe and compact speech-strength recognition. |
| `56ab7a3` | Customer history, prescription display and conversational checkout handoff. |

At `4110095` the Cloud isolated suite reported **65 passing modules and zero failures**. GitHub Actions [50253946018](https://github.com/OMKAR-G-7/Agentic-AI-Pharma-System/actions/runs/50253946018) also passed. The first browser Actions run reached its Playwright step and failed. Local Chromium reproduced a prescription-history assertion against a product label the page did not yet display.

On AWS, Ollama 0.40.24 generated a response with Llama 3.2 running on loopback. The separate live integration suite passed configured-model availability, structured intent, and structured medicine, strength and quantity extraction. Its SSM command was `7e07bed8-2b31-41f9-b9d5-c40e48258aaa`. Isolated Chromium, Tesseract English, and CPU Whisper dependencies are installed. Staging has a placeholder payment configuration. The application declines new payment attempts before calling Razorpay while that placeholder is configured.

AWS accepted the first private staging release at `4110095` (SSM `831cd633-0602-46c6-a349-75e30873b6e1`). Readiness confirmed the release on loopback and the staging database held 101 synthetic items. A deliberately incompatible older release failed readiness. The deployment restored the exact previous release, and the restored database and separate backup passed integrity checks with matching row counts (SSM `c915b16c-814f-432e-8d52-c7cc17fb8078`).

The owner deferred provisioning live Razorpay test credentials. Payment workflow verification continues with signed simulated callbacks and disposable records.
