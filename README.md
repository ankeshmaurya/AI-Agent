# AI Support System - Intelligent Customer Support Automation

A **LangGraph-based AI agent system** for automating customer support workflows using intelligent ticket classification, risk assessment, and automated resolution. Built with Flask, LangGraph, and Groq's efficient open-source LLM.

## 🎯 Overview

This project implements an end-to-end AI support system that:
- **Classifies** incoming tickets by intent (refund, return, order status, technical issues)
- **Assesses risk** using policy-aware evaluations and risk scoring
- **Resolves tickets** automatically using integrated tools (orders, refunds, knowledge base)
- **Validates quality** through automated QA checks
- **Escalates** complex cases for human review when needed
- **Learns from history** using cross-ticket memory system

### Workflow Architecture
```
Customer Ticket → Classifier → Risk Assessment → Resolver → QA Check → (Escalate / Resolve)
                                                                            ↓
                                              Memory-Augmented Resolution (Similar Cases)
```

## 🚀 Quick Start

### Prerequisites
- Python 3.8+
- Groq API Key (free at [console.groq.com](https://console.groq.com))
- Virtual environment tool (venv, conda, or similar)

### Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd Hackathon
   ```

2. **Create and activate virtual environment**
   ```bash
   # Windows
   python -m venv .venv
   .venv\Scripts\activate

   # macOS/Linux
   python -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   ```bash
   # Copy the example file
   cp .env.example .env
   
   # Edit .env and add your Groq API key
   # Get one free from: https://console.groq.com/keys
   ```

5. **Run the application**
   ```bash
   python main.py
   ```

6. **Open the dashboard**
   - Navigate to: http://127.0.0.1:5000
   - Submit a test ticket using the form
   - Watch real-time agent thinking logs

## 📋 Environment Configuration

### Required Variables
- **`OPENAI_API_KEY`** - Your Groq API key (get free from [console.groq.com](https://console.groq.com))
- **`OPENAI_BASE_URL`** - Set to `https://api.groq.com/openai/v1`
- **`OPENAI_MODEL`** - Model name (default: `llama-3.1-8b-instant`)

### Optional Features
- **`USE_LOCAL_DATA`** - Use local JSON datasets (default: `true`)
  - Set to `false` to use HTTP adapters instead
  - Requires: `customers.json`, `orders.json`, `products.json`, `tickets.json`
- **`ENABLE_PLANNER`** - Enable tool-using planner (default: `false`)
- **`ENABLE_MEMORY`** - Enable cross-ticket learning (default: `true`)

### See [.env.example](.env.example) for all configuration options.

## 📁 Project Structure

```
├── main.py                          # Application entry point
├── requirements.txt                 # Python dependencies
├── .env.example                     # Environment config template (COMMIT THIS)
├── .gitignore                       # Git ignore rules
│
├── app/
│   ├── api/
│   │   ├── server.py               # Flask app, REST endpoints, WebSocket
│   │   └── __init__.py
│   │
│   ├── graph/
│   │   ├── state.py                # Pydantic data models, enums
│   │   ├── nodes.py                # 5 workflow nodes (classifier, risk, resolver, qa, escalate)
│   │   ├── workflow.py             # LangGraph construction, routing logic
│   │   └── __init__.py
│   │
│   ├── llm/
│   │   ├── openai_client.py        # Groq API client with structured output
│   │   └── __init__.py
│   │
│   ├── tools/
│   │   ├── http_adapters.py        # Service adapters (orders, customers, refunds, KB, risk)
│   │   ├── interfaces.py           # Adapter contracts & request/response models
│   │   └── __init__.py
│   │
│   ├── memory/
│   │   ├── integration.py          # Memory-augmented resolver
│   │   ├── store.py                # JSONL persistence layer
│   │   └── __init__.py
│   │
│   ├── agents/
│   │   ├── planner.py              # Optional tool-using agent
│   │   └── __init__.py
│   │
│   ├── dashboard/
│   │   └── templates/
│   │       └── premium_dashboard.html  # Real-time monitoring UI
│   │
│   └── __init__.py
│
├── data/
│   └── ticket_memory.jsonl         # Memory store (auto-created)
│
├── customers.json                   # 10 sample customers
├── orders.json                      # 15 sample orders
├── products.json                    # 8 sample products
├── tickets.json                     # 20 sample support tickets
│
└── tests/
    ├── test_startup.py             # Startup verification tests
    └── __init__.py
```

## 🔧 API Endpoints

### REST API

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `POST` | `/v1/workflows/run` | Submit ticket, stream workflow |
| `GET` | `/v1/metrics` | Get ticket metrics |
| `GET` | `/v1/health` | Health check |
| `GET` | `/v1/memory/stats` | Memory system statistics |
| `GET` | `/` | Premium dashboard UI |

### Request Example
```bash
curl -X POST http://127.0.0.1:5000/v1/workflows/run \
  -H "Content-Type: application/json" \
  -d '{
    "customer_id": "C001",
    "channel": "email",
    "priority": "high",
    "message": "I was charged twice for order 123"
  }'
```

### WebSocket Events
- **`agent:thinking`** - Real-time agent log entries
- **`agent:state_update`** - Workflow state changes
- **`agent:complete`** - Workflow completion with final status

## 📊 Workflow Nodes

### 1. **Classifier Node**
- Detects ticket intent (refund, return, order_status, technical_issue, unknown)
- Outputs: intent, confidence score

### 2. **Risk Node**
- Assesses financial risk (low/medium/high)
- Checks policy violations
- Outputs: risk_level, risk_factors

### 3. **Resolver Node**
- Selects appropriate tool (orders, refunds, KB search)
- Executes action and records tool call
- Outputs: resolution_text, tool_used, tool_result

### 4. **QA Node**
- Validates resolution quality
- Checks: confidence, response completeness, policy compliance
- Outputs: approval_status (approve/revise/escalate)

### 5. **Escalate Node**
- Routes unresolved tickets to human review
- Outputs: final_status (resolved/escalated)

## 🤖 LLM Configuration

### Supported Models
- **Free Tier (Recommended):** `llama-3.1-8b-instant` (Fast, efficient)
- **Free Tier (Powerful):** `mixtral-8x7b-32768` (High quality)
- Other Groq models: Check [Groq Console](https://console.groq.com/docs/models)

### Response Format
The system uses **Pydantic schema-based structured output**:
- Falls back to schema-in-prompt when API doesn't support `response_format`
- Automatic retry with simpler payload on Groq 400 errors
- Full error context captured in logs

## 🧠 Memory System

The system learns from resolved cases to improve future resolutions:

### Features
- **Similar Case Retrieval:** Finds precedents for new tickets
- **Confidence Adjustment:** Boosts confidence if similar cases resolved well
- **Decision Logging:** Records all decisions for future reference

### Storage
- **Format:** JSONL (one JSON object per line)
- **Location:** `data/ticket_memory.jsonl`
- **Size:** Configurable retention policy

### Enable/Disable
```bash
# In .env
ENABLE_MEMORY=true              # Enable (default)
MEMORY_STORAGE_PATH=data/ticket_memory.jsonl
```

## 📊 Sample Data

### Included Datasets
- **customers.json** - 10 customers with tier (standard/premium/vip) and verification status
- **orders.json** - 15 orders with delivery dates and return windows
- **products.json** - 8 products with warranty and return policies
- **tickets.json** - 20 support tickets with expected actions for testing

### Switch to HTTP Adapters
To use external APIs instead of local JSON:
```bash
# In .env
USE_LOCAL_DATA=false
ORDERS_BASE_URL=http://your-orders-api.com
CUSTOMERS_BASE_URL=http://your-customers-api.com
# ... set other service URLs
```

## 🧪 Testing

### Run Verification Tests
```bash
# Check all imports and dependencies
python check_imports.py

# Verify system startup
python test_startup.py

# Run pytest (if configured)
pytest tests/
```

## 📈 Metrics & Monitoring

### Available Metrics
- Total tickets processed
- Resolved vs. escalated tickets
- Average resolution time
- Tool usage distribution
- Error/failure rates

### Access Metrics
```bash
# Via API
curl http://127.0.0.1:5000/v1/metrics

# Via Dashboard
# Open http://127.0.0.1:5000 → See "Metrics" panel
```

## 🔐 Security & Privacy

### API Key Management
- ✅ Use `.env` for local development only
- ✅ `.env` is in `.gitignore` (not committed)
- ✅ Use `.env.example` as template
- ✅ For production: Use environment variables or secrets management
- ⚠️ **Never commit actual API keys, secrets, or tokens**

### CORS & Origin Control
- Configured origins: `localhost:5000`, `127.0.0.1:5000`
- Modify `ALLOWED_ORIGINS` in `.env` for production

### Data Protection
- All ticket data stored locally by default
- Memory system uses JSONL for simple auditing
- No data sent to third-party services except Groq API

## 🚢 Deployment

### Development
```bash
python main.py
```

### Production (Gunicorn)
```bash
pip install gunicorn
gunicorn --workers 4 --bind 0.0.0.0:5000 main:app
```

### Docker (Optional)
```bash
docker build -t ai-support-system .
docker run -p 5000:5000 --env-file .env ai-support-system
```

## 📚 Additional Documentation

- [Dashboard Implementation Guide](DASHBOARD_IMPLEMENTATION_SUMMARY.md)
- [Memory System Architecture](MEMORY_ARCHITECTURE.md)
- [Production Review](PRODUCTION_REVIEW.md)
- [API Reference](DASHBOARD_API_REFERENCE.md)

## 🆘 Troubleshooting

### "OPENAI_API_KEY not found"
- Ensure `.env` file exists in project root
- Run: `cp .env.example .env`
- Add your Groq API key to `.env`

### "Model not found" or "Model decommissioned"
- Check available models: https://console.groq.com/docs/models
- Update `OPENAI_MODEL` in `.env`

### Dashboard shows "Unexpected token '<'"
- Ensure backend is running on http://127.0.0.1:5000
- Check Flask logs for errors
- Verify no firewall blocking requests

### "TemplateNotFound: premium_dashboard.html"
- Ensure you're in project root directory when running `python main.py`

## 📝 License

This project is part of a hackathon/assignment. See individual files for copyright information.

## 🤝 Contributing

1. Create a feature branch: `git checkout -b feature/your-feature`
2. Commit changes: `git commit -m "Add your feature"`
3. Push to branch: `git push origin feature/your-feature`
4. Open a pull request

## 📬 Support

For issues, questions, or suggestions:
1. Check existing documentation in the root directory
2. Review [troubleshooting section](#-troubleshooting) above
3. Check Flask/LangGraph logs for detailed error messages

---

**Last Updated:** April 2026  
**Status:** Production Ready ✅
