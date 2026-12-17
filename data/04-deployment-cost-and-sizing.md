# Deployment Sizing, Cost Tiers & Operations Guide

**Document ID:** ARCH-COST-2026-08  
**Last Reviewed:** November 2026  

## 1. Recommended Environment Tiers

Organizations deploying the Foundry Voice & RAG pattern typically choose between two reference tiers:

### Tier A — Demo & Pilot (Low Fixed Cost)
Designed for proof-of-concept workshops, executive briefings, and up to 25 concurrent demo users.
- **Azure Container Apps**: Consumption plan, 0.5 vCPU / 1 GiB RAM, `minReplicas: 1` during demos (or `0` when idle), `maxReplicas: 3`. Estimated compute: **$15–$35/month** when active ~4 hours/day.
- **Azure AI Search**: **Basic** SKU (1 replica, 1 partition) for up to 15 GB of indexed documents and 2M vectors (~**$75/month**), or reuse an existing Standard S1 service (~**$250/month**).
- **Microsoft Foundry Models**: Pay-as-you-go token pricing for `gpt-5` (text chat) and `text-embedding-3-small` (indexing/query embeddings), plus Voice Live audio minutes for real-time voice sessions. Typical pilot usage: **$30–$120/month** depending on voice call volume.
- **Azure Container Registry**: Basic SKU (~**$5/month**).
- **Log Analytics & Application Insights**: Pay-as-you-go (~**$5–$15/month** for pilot volume).

### Tier B — Production High-Availability (Enterprise / Municipal Scale)
Designed for 200+ daily active users, 99.9% SLA, private networking, and zero cold starts.
- **Azure Container Apps**: Consumption or Dedicated Workload Profile, 1.0 vCPU / 2 GiB RAM, `minReplicas: 2`, `maxReplicas: 10` across Availability Zones (~**$140–$280/month**).
- **Azure AI Search**: **Standard S1** with **2 replicas** (for 99.9% read SLA) and Semantic Ranker Standard (~**$500/month**).
- **Microsoft Foundry Models**: Global Standard or Data Zone Standard deployments (or Provisioned Throughput Units for deterministic high-volume latency). Variable usage: **$400–$1,500+/month**.
- **Networking & Security**: Azure Virtual Network integration, Private Endpoints for Foundry and AI Search, Azure Front Door Standard/Premium with Web Application Firewall (WAF) (~**$150–$350/month**).

## 2. Latency & Audio Quality Best Practices

- Keep the Container App in a nearby US region (`eastus2` or `westus2`) to minimize WebSocket round-trip time to Microsoft Foundry Voice Live.
- Enable **Azure Deep Noise Suppression** (`azure_deep_noise_suppression`) and **Server Echo Cancellation** (`server_echo_cancellation`) in the Voice Live session configuration so laptop microphones do not trigger false barge-ins when speakers play assistant audio.
- Use **24 kHz 16-bit Linear PCM** (`pcm16`) mono audio end-to-end to avoid unnecessary server-side transcoding latency.
