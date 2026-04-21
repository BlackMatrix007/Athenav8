# ATHENA v8 — Complete AI Trading Intelligence Platform
**Creator: LEE · wilsonmutiga338@gmail.com**
**Stack: Python FastAPI + PostgreSQL + Redis + React · Deploy: Railway.app**

---

## WHAT THIS IS

Full-stack production platform. Multi-user. Runs in the cloud.
Every signal passes through the complete 12-stage pipeline:
`L1→L2→L3→Meta-Galaxy→Claude AI→NNFX→Kill Check→Safety→Binance Exec→L5 Memory→RL²→L6 Metacog`

---

## DEPLOY TO RAILWAY (20 minutes)

### Step 1 — Create Railway account
Go to railway.app. Sign up with GitHub.

### Step 2 — Create new project
Click "New Project" → "Deploy from GitHub repo" → connect this repo.

### Step 3 — Add PostgreSQL
In your project: "New" → "Database" → "PostgreSQL". Railway auto-injects `DATABASE_URL`.

### Step 4 — Add Redis
"New" → "Database" → "Redis". Railway auto-injects `REDIS_URL`.

### Step 5 — Configure backend service
In the backend service → Variables → Add:
```
SECRET_KEY=your-random-secret-key-here
ANTHROPIC_API_KEY=sk-ant-your-key-here   (optional — for Claude AI)
MPESA_CONSUMER_KEY=...                    (optional — for M-Pesa)
MPESA_CONSUMER_SECRET=...                 (optional)
MPESA_SHORTCODE=...                       (optional)
MPESA_PASSKEY=...                         (optional)
MPESA_CALLBACK_URL=https://your-backend.railway.app/subscriptions/mpesa-callback
```

### Step 6 — Configure frontend service
In the frontend service → Variables → Add:
```
VITE_API_URL=https://your-backend.railway.app
VITE_WS_URL=wss://your-backend.railway.app/ws
```

### Step 7 — Deploy
Railway auto-deploys on push. Takes 3-5 minutes.

### Step 8 — Create admin account
After deploy, register at your frontend URL. Then in Railway PostgreSQL shell:
```sql
UPDATE users SET is_admin = true WHERE email = 'wilsonmutiga338@gmail.com';
```

---

## LOCAL DEVELOPMENT

### Prerequisites
- Docker + Docker Compose
- Node.js 20+
- Python 3.12+

### Run locally
```bash
# Clone and start everything
docker-compose up

# Backend: http://localhost:8000
# Frontend: http://localhost:5173
# API docs: http://localhost:8000/docs
```

### Without Docker
```bash
# Backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Edit with your values
uvicorn main:app --reload

# Frontend
cd frontend
npm install
npm run dev
```

---

## ARCHITECTURE

```
athena-v8/
├── backend/
│   ├── main.py              FastAPI app + WebSocket server
│   ├── config.py            Settings (env vars)
│   ├── engine/
│   │   ├── grs.py           GRS signal engine (20-agent consensus)
│   │   ├── pipeline.py      Full 12-stage pipeline
│   │   ├── rl2.py           RL² Q-learning optimizer
│   │   └── metacog.py       L6 metacognition
│   ├── broker/
│   │   └── binance.py       Server-side Binance API (signed requests)
│   ├── backtest/
│   │   └── engine.py        Full pipeline backtest on real data
│   ├── api/
│   │   ├── auth.py          JWT auth
│   │   ├── signals.py       Signal endpoints
│   │   ├── portfolio.py     Portfolio + broker
│   │   ├── backtest.py      Backtest with SSE streaming
│   │   └── subscriptions.py M-Pesa + plans
│   └── models/models.py     SQLAlchemy models
├── frontend/
│   └── src/
│       ├── App.jsx           React router
│       ├── lib/api.js        API client + WebSocket hook
│       ├── store/index.js    Zustand state
│       └── pages/            Dashboard, Broker, Backtest, Portal...
├── railway.toml              Railway deploy config
├── docker-compose.yml        Local dev
└── README.md                 This file
```

---

## API ENDPOINTS

| Method | Path | Description |
|--------|------|-------------|
| POST | /auth/register | Create account |
| POST | /auth/login | Get JWT token |
| GET | /auth/me | Current user |
| GET | /signals/latest | Latest signal for symbol |
| GET | /signals/history | Signal history |
| POST | /signals/generate | Generate signal now |
| GET | /signals/multi-asset | All 4 assets |
| GET | /portfolio/ | Portfolio state |
| POST | /portfolio/order | Place order |
| GET | /portfolio/trades | Trade history |
| POST | /portfolio/api-keys | Save Binance keys |
| GET | /backtest/run | SSE backtest stream |
| GET | /backtest/history | Past backtests |
| GET | /subscriptions/me | My plan |
| POST | /subscriptions/subscribe | Subscribe/upgrade |
| GET | /subscriptions/admin/all | MRR + all clients |
| WS | /ws | Live signal feed |

---

## SUBSCRIPTION PLANS

| Plan | Price USD | Price KES | Features |
|------|-----------|-----------|---------|
| Starter | $9/month | KES 1,170 | Signals, pipeline, multi-asset |
| Professional | $29/month | KES 3,770 | + Claude AI, alerts, backtest |
| Institution | $99/month | KES 12,870 | + Live broker, rebalancing, API |

---

## SIGNAL PIPELINE

```
L1 · ACTIVE PERCEPTION      Price, vol, momentum, sentiment, macro
        ↓
L2 · WORLD MODEL            Causal graph, multi-timescale predictions
        ↓
L3 · GOALS & EMOTIONS       Priority stack, ethics veto
        ↓
META-GALAXY                 4 galaxies × NNFX clones + 400 universe scan
        ↓
CLAUDE AI                   Real Anthropic API reasoning (if key set)
        ↓
NNFX FILTERS                8 quality checks — needs 6/8 to pass
        ↓
KILL CHECK                  Hard stop — overrides everything
        ↓
SAFETY LIMITS               Daily loss, drawdown, position size
        ↓
BINANCE EXEC                Server-side signed order placement
        ↓
L5 · MEMORY                 STM→Episodic→Semantic consolidation
        ↓
RL² UPDATE                  Q-learning skill optimizer
        ↓
L6 · METACOG                Error detection, strategy selection
        ↓
        ↺ LOOP (every 60 seconds)
```

---

## CREATOR

**LEE** — System Architect · wilsonmutiga338@gmail.com
Authority: Root · Layer 0 · All subsystems · v1→v8
© 2026 GRS Capital · ATHENA · All rights reserved
