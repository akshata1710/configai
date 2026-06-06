# ConfigAI — Intelligent Cloud Observability Platform

A production-grade distributed platform for configuration management, real-time metrics, and AI-powered incident intelligence. Engineers query live infrastructure in natural language via an LLM backed by a custom MCP server and RAG pipeline over incident history.

> Mirrors the Azure Dev Services suite: App Configuration · Managed Redis · Managed Grafana · Diagnostics

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│              React + TypeScript Dashboard            │
│    Config Editor │ Metrics Charts │ AI Chat Panel   │
└───────────────────────┬─────────────────────────────┘
                        │ REST / WebSocket
┌───────────────────────▼─────────────────────────────┐
│           .NET Core API Gateway (C#)                 │
│        JWT Auth · Rate Limiting · Routing            │
└────┬──────────────────┬──────────────────┬───────────┘
     │                  │                  │
┌────▼────┐      ┌──────▼──────┐   ┌──────▼──────┐
│ Config  │      │   Metrics   │   │  RAG + MCP  │
│ Service │      │   Service   │   │   Server    │
│  Java   │      │   Python    │   │   Python    │
│Spring   │      │   Flask     │   │  pgvector   │
│  Boot   │      │   Kafka     │   │  LLM (API)  │
└────┬────┘      └──────┬──────┘   └─────────────┘
     │                  │
┌────▼──────────────────▼──────────────────────────────┐
│  PostgreSQL + pgvector │ Redis │ Kafka │ TimescaleDB  │
└──────────────────────────────────────────────────────┘
```

## Services

| Service | Stack | Port | Purpose |
|---|---|---|---|
| `gateway` | ASP.NET Core (C#) | 8080 | Auth, routing, rate limiting |
| `config-service` | Java 17 / Spring Boot | 8081 | Versioned config + feature flags |
| `metrics-service` | Python / Flask | 8082 | Time-series ingestion + alerting |
| `rag-service` | Python / FastAPI | 8083 | RAG pipeline + semantic search |
| `mcp-server` | Python | 8084 | MCP tools for LLM |
| `frontend` | React + TypeScript | 3000 | Dashboard UI |

## Quick Start

### Prerequisites
- Docker + Docker Compose
- Node.js 20+
- .NET 8 SDK
- Java 17+
- Python 3.11+

### Run locally

```bash
git clone https://github.com/YOUR_USERNAME/configai.git
cd configai

# Copy env vars
cp .env.example .env
# Add your LLM API key to .env

# Start all services
docker compose up --build

# Frontend (separate terminal)
cd frontend && npm install && npm run dev
```

Open http://localhost:3000

### Environment variables

```env
LLM_API_KEY=your_anthropic_or_openai_key
LLM_MODEL=claude-sonnet-4-20250514
POSTGRES_URL=postgresql://configai:configai@postgres:5432/configai
REDIS_URL=redis://redis:6379
KAFKA_BOOTSTRAP=kafka:9092
JWT_SECRET=change_me_in_production
```

---

## Load Test Results

Tested with k6 at sustained 60 req/s across all endpoints:

| Endpoint | p50 | p95 | p99 | Error rate |
|---|---|---|---|---|
| `GET /configs/{service}` | 4ms | 12ms | 18ms | 0% |
| `GET /metrics/{service}` | 8ms | 24ms | 31ms | 0% |
| `POST /rag/search` | 180ms | 340ms | 410ms | 0% |
| `POST /mcp/query` | 1.2s | 2.1s | 2.8s | 0.2% |

> MCP/LLM latency is network-bound (external API call). All infrastructure endpoints sub-100ms p95.

Run the load test yourself:
```bash
cd infra/scripts
k6 run load_test.js
```

---

## Key Features

### RAG Pipeline
Embeds past incident reports into pgvector. When an alert fires, automatically retrieves the 3 most semantically similar past incidents and injects them into the LLM prompt — surfacing root-cause context before the engineer even opens a terminal.

### MCP Server
Custom Model Context Protocol server exposing tools:
- `get_config(service, env)` — fetch live config for any service/environment
- `query_metrics(service, timerange, percentile)` — retrieve p50/p95/p99 latency
- `list_active_alerts()` — current firing alerts with severity
- `get_incident_history(days)` — recent incidents with resolution notes

### Config Service
- Environment-scoped configs (dev / staging / prod)
- Full version history with diff view
- Percentage-based feature flag rollouts
- Audit trail — every change logged with author + timestamp

### Metrics & Observability
- Kafka-based metric ingestion pipeline
- Rolling p50/p95/p99 aggregates via TimescaleDB
- Prometheus-compatible `/metrics` endpoint (Grafana-ready)
- Threshold-based alert rules with webhook delivery

---

## Project Structure

```
configai/
├── gateway/              # ASP.NET Core API gateway (C#)
├── config-service/       # Spring Boot config management (Java)
├── metrics-service/      # Flask metrics + alerting (Python)
├── rag-service/          # RAG pipeline + FastAPI (Python)
├── mcp-server/           # MCP server + tools (Python)
├── frontend/             # React + TypeScript dashboard
├── infra/
│   ├── docker/           # Per-service Dockerfiles
│   ├── k8s/              # Kubernetes manifests + HPA
│   └── scripts/          # Load test, seed scripts
├── .github/workflows/    # CI/CD per service
└── docs/                 # Architecture diagrams, ADRs
```

---

## CI/CD

Each service has its own GitHub Actions pipeline:
1. Lint + format check
2. Unit tests (with coverage gate ≥ 80%)
3. Build Docker image
4. Push to container registry
5. Deploy to Kubernetes
6. k6 smoke test (p95 threshold gate — pipeline fails on regression)

---

## Tech Stack

**Languages:** C# · Java · Python · TypeScript  
**Frameworks:** ASP.NET Core · Spring Boot · Flask · FastAPI · React  
**Databases:** PostgreSQL + pgvector · Redis · Kafka · TimescaleDB  
**AI/ML:** LLM API (Claude / OpenAI) · pgvector embeddings · MCP protocol  
**Infra:** Docker · Kubernetes · HPA · GitHub Actions · k6
# configai
