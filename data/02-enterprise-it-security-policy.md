# Enterprise Cloud & AI Governance Policy

**Document ID:** POL-AI-2026-04  
**Effective Date:** January 15, 2026  
**Owner:** Office of Enterprise Architecture & Information Security  

## 1. Keyless Authentication Standard

All production and demonstration AI workloads hosted on Azure **must disable local API keys** (`disableLocalAuth: true`) on Microsoft Foundry resources wherever supported and authenticate exclusively with **Microsoft Entra ID** via Managed Identities.

Required least-privilege Role-Based Access Control (RBAC) assignments for the application Managed Identity:
- **Cognitive Services OpenAI User** and **Cognitive Services User** on the Microsoft Foundry resource.
- **Search Index Data Reader** on the Azure AI Search service (when Entra ID data-plane auth is enabled).
- **AcrPull** on the Azure Container Registry hosting application images.

Never embed bearer tokens, Cognitive Services keys, or Search admin keys in client-side browser JavaScript or Git repositories.

## 2. Data Privacy & Model Training Commitments

- Customer prompts, uploaded files, audio streams, and grounding passages sent to Microsoft Foundry are **never used to train Microsoft or third-party foundation models**.
- All conversational logs written to Application Insights or Log Analytics must redact personally identifiable information (PII) such as Social Security numbers, credit card numbers, and home addresses before retention.
- Default conversation retention for ephemeral demo sessions is **in-memory only** (cleared when the browser session ends), while audit telemetry is retained for **30 days** in non-production and **90 days** in production.

## 3. Grounding & Hallucination Controls

Every knowledge-base assistant deployed under this policy must enforce three controls:
1. **Mandatory Retrieval**: For organizational policy, SLA, procurement, or architecture questions, the model must invoke `search_knowledge_base` before answering.
2. **Explicit Citations**: Every factual claim drawn from retrieved passages must include a clickable source citation (`[chunk_id]`) so the reviewer can inspect the exact excerpt.
3. **Graceful Abstention**: If the knowledge base does not contain sufficient evidence, the assistant must clearly state what is unknown rather than inventing figures, dates, or policy rules.

## 4. Approved Deployment Regions

Primary approved US regions for commercial and public-sector workloads requiring US data residency:
- **East US 2** (`eastus2`) — Primary hosting region for Container Apps, Container Registry, and Log Analytics.
- **West US** (`westus`) and **Central US** (`centralus`) — Approved US Data Zone regions for Microsoft Foundry Voice Live and model inference.
- **East US** (`eastus`) — Approved region for Azure AI Search and paired disaster recovery storage.
