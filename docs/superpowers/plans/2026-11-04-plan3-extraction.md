# SmartAP India — Plan 3: AI Extraction & Confidence Scoring Implementation Plan

**Goal:** Implement hybrid AI invoice extraction: provider-agnostic multimodal LLM adapter (with mock, Gemini, and OpenAI options), structured extraction schema with per-field confidence scores, vendor template cache, human review queue routing for low-confidence fields, and confirmation loop.

**Architecture:**
- Python 3.12 + FastAPI backend
- Structured JSON extraction with `FieldConfidence[T]` (value + confidence score 0.0–1.0)
- `BaseLLMClient` protocol with `MockLLMClient` for tests and `GeminiLLMClient` / `OpenAILLMClient` for production
- `VendorTemplate` model with Postgres RLS tracking repeated layouts to bypass LLM after 3 confirmations
- Automated routing: `status="extracted"` if confidence >= 0.85, else `status="needs_review"`
- Audit trail on extraction and review actions

---

## Tasks Breakdown

- **Task 1: Extraction Schemas & Confidence Modeling**
  - Files: `app/schemas/extraction.py`, `tests/test_extraction_schemas.py`
  - Functionality: Models for header, line items, and per-field confidence scoring.
- **Task 2: Provider-Agnostic LLM Adapter**
  - Files: `app/services/llm/base.py`, `app/services/llm/mock.py`, `app/services/llm/factory.py`, `app/config.py` updates, `tests/test_llm_adapter.py`
  - Functionality: Protocol, deterministic mock client for reproducible tests, and factory.
- **Task 3: Vendor Template Cache Model & Migration**
  - Files: `app/models/template.py`, `alembic/versions/0005_vendor_templates.py`, `tests/test_template_models.py`
  - Functionality: `vendor_templates` table with Postgres RLS, storing learned layouts and confirmation counts.
- **Task 4: Extraction Pipeline Service**
  - Files: `app/services/extraction.py`, `tests/test_extraction_pipeline.py`
  - Functionality: Orchestrate document loading, LLM extraction, invoice/line population, audit logging, and confidence threshold routing.
- **Task 5: Extraction API Routes & Confirmation Workflow**
  - Files: `app/api/routes/extraction.py`, wire to `app/main.py`, `tests/test_extraction_api.py`
  - Functionality: `POST /invoices/{id}/extract`, `GET /invoices/{id}/extracted-data`, `POST /invoices/{id}/confirm`.
- **Task 6: Full Suite Verification & Operating Documentation**
  - Update `PROGRESS.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`.
