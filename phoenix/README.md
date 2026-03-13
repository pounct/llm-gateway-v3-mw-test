# Phoenix LLM Gateway v2

**Intelligent AI Model Orchestration Layer**

[![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)](https://github.com/pounct/llm-gateway-v2)
[![Python](https://img.shields.io/badge/python-3.10+-green.svg)](https://python.org)
[![License](https://img.shields.io/badge/license-MIT-orange.svg)](LICENSE)

---

## 🚀 Overview

Phoenix is a production-ready LLM Gateway that provides intelligent model orchestration with automatic fallback, cost optimization, and model-level health checking.

### Key Features

- 🆓 **Free Tier by Default** - Uses OllamaFreeAPI for 50+ free models
- 🔄 **Smart Fallback Chain** - Never fails if one provider is down
- 💰 **Budget Pre-Check** - Block requests before spending money
- 🏥 **Model-Level Health** - Track which models are actually available
- 🎯 **Intent Routing** - Automatically select best model for the task
- 📊 **Full Observability** - Request tracking, cost monitoring, usage stats

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     PHOENIX LLM GATEWAY                          │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐         │
│  │ OllamaFree  │───▶│  Self-Host  │───▶│   OpenAI    │         │
│  │   (FREE)    │    │   Ollama    │    │   (PAID)    │         │
│  │  50+ models │    │  Your infra │    │   GPT-4     │         │
│  └─────────────┘    └─────────────┘    └─────────────┘         │
│         ▲                  ▲                  ▲                 │
│         │                  │                  │                 │
│         └──────────────────┼──────────────────┘                 │
│                            │                                     │
│                     ┌──────┴──────┐                             │
│                     │ Smart Router │                             │
│                     └──────┬──────┘                             │
│                            │                                     │
│              ┌─────────────┼─────────────┐                      │
│              │             │             │                       │
│        ┌─────┴─────┐ ┌─────┴─────┐ ┌─────┴─────┐               │
│        │   Code    │ │ Creative  │ │  Simple   │               │
│        │  codellama│ │   llama3  │ │  mistral  │               │
│        └───────────┘ └───────────┘ └───────────┘               │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📦 Installation

```bash
# Clone repository
git clone https://github.com/pounct/llm-gateway-v2.git
cd llm-gateway-v2

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables (optional)
export OPENAI_API_KEY=sk-...  # For paid fallback
```

---

## 🔧 Quick Start

### 1. Start the Gateway

```bash
uvicorn phoenix.api.main:app --host 0.0.0.0 --port 8000
```

### 2. Generate Text

```bash
curl -X POST http://localhost:8000/v1/generate \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-api-key" \
  -d '{
    "prompt": "Write a Python function to reverse a string",
    "model": "llama3.2:latest"
  }'
```

### 3. Response

```json
{
  "response": "def reverse_string(s):\n    return s[::-1]\n\n# Example usage:\nprint(reverse_string('hello'))  # Output: 'olleh'",
  "latency_ms": 1234.56,
  "cached": false,
  "model": "llama3.2:latest",
  "provider": "ollama_free",
  "request_id": "req_1699999999999"
}
```

---

## 🔄 Fallback Chain

Phoenix automatically tries providers in order:

| Priority | Provider | Cost | Models | Use Case |
|----------|----------|------|--------|----------|
| 1 | **OllamaFreeAPI** | FREE | 50+ | Default choice |
| 2 | **Self-Hosted Ollama** | FREE | Custom | Your infrastructure |
| 3 | **OpenAI** | PAID | GPT-4/3.5 | Premium fallback |

**Never pays unless necessary!**

---

## 🎯 Intent Routing

Phoenix automatically classifies prompts and routes to appropriate models:

| Intent | Example | Models |
|--------|---------|--------|
| **code** | "Write a Python function" | codellama, deepseek-coder |
| **creative** | "Write a poem about AI" | llama3:70b, claude-3 |
| **simple** | "Explain machine learning" | mistral:7b, llama3:8b |
| **general** | "Hello, how are you?" | llama3:8b, gpt-3.5 |

---

## 💰 Budget Management

### Pre-Check (Prevents Waste)

```python
# Before making any API calls:
estimated_cost = estimate_cost_with_buffer(prompt, model, buffer=1.2)

if estimated_cost > remaining_budget:
    raise BudgetExceededError(...)  # Block request
```

### Post-Check (Alerting)

```python
# After generation:
if actual_cost > budget:
    log_alert("Budget exceeded during generation")
```

---

## 🏥 Model-Level Health Check

### Startup Scan

```
🚀 Phoenix starting...
🔍 Scanning servers for models...
   ✓ server-1: 5 models (llama3, mistral, codellama...)
   ✓ server-2: 3 models (llama3, phi3...)
   ✓ OllamaFreeAPI: 50+ models
```

### Periodic Refresh (every 10 min)

- Re-scans all servers
- Updates model availability
- Tracks failure rates

### Failure Invalidation

- 3 consecutive failures → Model marked unavailable
- Success → Reset failure count

---

## 📊 API Reference

### Generate Text

```http
POST /v1/generate
Content-Type: application/json
X-API-Key: your-key

{
  "prompt": "Your prompt here",
  "model": "llama3.2:latest",  // optional
  "use_cache": true             // optional
}
```

### List Models

```http
GET /v1/models
```

### Check Usage

```http
GET /v1/usage
X-API-Key: your-key
```

### Provider Status

```http
GET /v1/providers/status
```

---

## 🔒 Error Handling

All errors return structured JSON:

```json
{
  "error": {
    "code": "PROVIDERS_UNAVAILABLE",
    "message": "All AI providers are currently unavailable",
    "details": {
      "attempted_providers": ["ollama_free", "ollama", "openai"],
      "last_error": "Connection timeout"
    },
    "request_id": "req_1699999999999"
  }
}
```

### Error Codes

| Code | HTTP | Description |
|------|------|-------------|
| `PROVIDERS_UNAVAILABLE` | 503 | All providers failed |
| `MODEL_NOT_FOUND` | 404 | Model unavailable |
| `BUDGET_EXCEEDED` | 402 | Insufficient budget |
| `AUTHENTICATION_ERROR` | 401 | Invalid API key |
| `RATE_LIMIT_EXCEEDED` | 429 | Too many requests |
| `TIMEOUT` | 504 | Request timeout |

---

## 📁 Project Structure

```
phoenix/
├── api/
│   ├── main.py              # FastAPI entry point
│   └── schemas.py           # Request/Response models
│
├── llm/
│   ├── providers/
│   │   ├── registry.py      # Provider pool + fallback
│   │   ├── ollama_free_provider.py  # OllamaFreeAPI
│   │   ├── smart_ollama_provider.py  # Self-hosted
│   │   └── openai_provider.py        # OpenAI
│   │
│   ├── routing/
│   │   ├── smart_router.py  # Intent routing
│   │   └── classifier.py    # Prompt classification
│   │
│   ├── monitoring/
│   │   ├── model_availability.py  # Health tracking
│   │   └── server_monitor.py      # Latency stats
│   │
│   ├── caching/
│   │   └── semantic_cache.py  # Best-match cache
│   │
│   └── embeddings/
│       └── local_embedder.py    # SentenceTransformer
│
├── billing/
│   ├── calculator.py        # Cost estimation
│   └── pricing.py           # Pricing data
│
├── security/
│   └── middleware.py        # Auth + Budget
│
├── db/
│   ├── models.py            # SQLAlchemy models
│   ├── crud.py              # DB operations
│   └── database.py          # Connection
│
├── errors.py                # Error types
└── config.py                # Configuration
```

---

## 🧪 Testing

```bash
# Run all tests
pytest phoenix/tests -v

# Run specific test file
pytest phoenix/tests/test_integration.py -v

# Run with coverage
pytest phoenix/tests --cov=phoenix --cov-report=html
```

---

## 🔗 Related Projects

- [OllamaFreeAPI](https://github.com/mfoud444/ollamafreeapi) - Free distributed Ollama gateway
- [Ollama](https://github.com/ollama/ollama) - Local LLM runtime

---

## 📝 License

MIT License - See [LICENSE](LICENSE)

---

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing`)
5. Open a Pull Request

---

## 📧 Contact

- **Author**: Phoenix Team
- **GitHub**: [pounct/llm-gateway-v2](https://github.com/pounct/llm-gateway-v2)
