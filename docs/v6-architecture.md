# PharmAgent V6 architecture

Customers use the Jinja storefront or conversational text and voice endpoints. FastAPI enforces authentication and calls the shared catalogue, cart, prescription, order and payment services. All durable business data resides in SQLite. The application uses LangGraph checkpoints for conversational state and local Ollama for interpretation. Faster Whisper decodes audio on the CPU. ChromaDB and Sentence Transformers provide the existing retrieval functionality.

| Responsibility | Authoritative component |
| --- | --- |
| Product, strength and saleability | Catalogue and inventory records, with exact strength checks and confirmation for ambiguous matches. |
| Cart, quote and saved address | Customer-owned carts, versioned checkout snapshots and delivery services. |
| Prescription review | Approved pharmacist session and a recorded review. OCR provides draft extraction. |
| Payment | Razorpay test mode, signature and amount verification, reconciliation records and fulfilment checks. |
| Orders and invoices | Transactional order services and durable worker queues. |
| Recovery and operations | Worker health and administrator-gated diagnostics, restocking and backups. |

SQLite initialization runs on the normal FastAPI startup path, before workers start. Startup migrates the current schema in a transaction and tracks applied versions. A legacy inconsistency that prevents an integrity constraint blocks migration so operators can resolve it with an intact backup.

Staging uses a versioned app checkout, a SQLite store under the staging root, a single systemd process and loopback network listeners. See the [staging deployment guide](v6-deployment-guide.md).
