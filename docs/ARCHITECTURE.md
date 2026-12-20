# System design

One FastAPI process serves a modular monolith. React runs on localhost with a same-origin development proxy. Group app/modules by auth, shops, employees, shifts, products, recipes, inventory, billing, purchases, reporting, audit, voice, agents and authorization. Core owns settings, sessions, errors, request IDs and structured logging. Routes and tools adapt typed input to the same application services. Services own transactions and call an authorization interface. SQLAlchemy, cedarpy and inference adapters remain outside business rules.

~~~mermaid
flowchart LR
 UI[React POS] --> API[FastAPI]
 API --> Services[Domain services]
 API --> Local[PyAV / enrollment quality checks]
 Local -->|consented audio| Cloud[pyannoteAI voiceprint and identify]
 Cloud -->|matched speech after Cedar approval| STT[Amazon Transcribe Streaming or Deepgram]
 STT --> Agent[Strands]
 Agent <--> Chat[OpenRouter chat]
 Agent --> Tools[Scoped tools]
 Tools --> Services
 Services --> Cedar[Local Cedar]
 Services --> DB[(SQLite)]
 Services --> Receipt[Invoice renderer]
~~~

One bounded CPU worker loads Silero once for enrollment checks. Run blocking decode, model and synchronous database work off the event loop. Reject excess inference requests with a retryable busy state. Keep network calls outside transactions. Use a fresh database session per service call. Recheck session validity after every external wait. Manual routes must start and work without model files or cloud credentials.

## Agent tool execution

~~~mermaid
sequenceDiagram
 participant A as Strands
 participant T as Typed tool
 participant S as Service
 participant U as POS
 A->>T: Propose items and quantities
 T->>S: Attach server command context
 S->>S: Cedar, resolve aliases, validate lines
 S-->>U: Versioned draft or clarification
 U->>S: Review tender and request preview
 S-->>U: Bound expiring action
 U->>S: Explicit confirm with key
 S->>S: Reauthorize and transact
 S-->>U: Receipt and refreshed balances
~~~

Expose scoped search, price, draft read/edit, inventory, sales and preparation tools only. Use a request-local agent with a bounded summary of the current draft and last line keyed by shop, employee and session. Clear on logout. Accumulate proposed edits in memory and apply a single validated change set after a successful turn. A timeout discards proposals. The model cannot call confirmation, change roles or supply prices.

For a later shortage request, authorize each sales, consumption and stock read. Sum today's net recipe movements in branch time, assume equal demand tomorrow, compute max(0, demand minus balance) in base units and prepare a supplier draft for review. A denied read stops the workflow.
