# Deployment Information — Day 14 Final Project

## Public URL
https://agent-production-ba85a638.up.railway.app

## Platform
Railway (Project: `handsome-comfort`, Environment: `production`, Service: `agent` + `Redis` — cấu hình tại [06-lab-complete/railway.toml](06-lab-complete/railway.toml))

## Test Commands (4 lệnh tự kiểm theo CP6 — `CHECKPOINTS.md`)

```bash
export BASE="https://agent-production-ba85a638.up.railway.app"
export AGENT_API_KEY="<YOUR_AGENT_API_KEY>"

# 1. Health Check (Liveness) -> 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"

# 2. Readiness Check (Redis connection) -> 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"

# 3. Protected endpoint without API Key -> 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -d '{"question":"Hello"}'

# 4. Protected endpoint with valid API Key -> 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'
```

### Chi tiết lệnh kiểm thử đầy đủ response (Kết quả thực tế từ Railway):

```bash
# 1. Health Check (Liveness)
$ curl https://agent-production-ba85a638.up.railway.app/health
{"status":"ok","environment":"production","uptime_seconds":31.97}

# 2. Readiness Check (Redis Connected)
$ curl https://agent-production-ba85a638.up.railway.app/ready
{"status":"ready","redis":"connected"}

# 3. API Test (Without API Key -> 401 Unauthorized)
$ curl -X POST https://agent-production-ba85a638.up.railway.app/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
{"detail":"Invalid or missing API key in X-API-Key header"}

# 4. API Test (With valid X-API-Key -> 200 OK)
$ curl -X POST https://agent-production-ba85a638.up.railway.app/ask \
  -H "X-API-Key: $AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","user_id":"test","cost_usd":1.83e-05}
```

## Environment Variables Set on Platform
- `PORT` (Platform tự động cấp hoặc đặt `8000`)
- `ENVIRONMENT` (`production`)
- `REDIS_URL` (Chuỗi kết nối tới dịch vụ Redis trên Railway / Render)
- `AGENT_API_KEY` (Secret API Key đặt qua biến môi trường trên nền tảng, không lưu trong code)
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)
- `MONTHLY_BUDGET_USD` (`10.0`)
- `LOG_LEVEL` (`INFO`)

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
