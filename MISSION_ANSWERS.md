# Day 14 Lab — Mission Answers

> **Môn học:** AICB-P1 · Day 14 — Deployment, Benchmark & Observability  
> **Hình thức:** Cá nhân (Lớp K5 — L3B)

---

## Part 1: Localhost vs Production (8 điểm)

### Exercise 1.1: Phát hiện các Anti-patterns trong `01-localhost-vs-production/develop/app.py`

Qua phân tích [01-localhost-vs-production/develop/app.py](01-localhost-vs-production/develop/app.py) và đối chiếu với [01-localhost-vs-production/production/app.py](01-localhost-vs-production/production/app.py), có **6 anti-pattern nghiêm trọng** khiến code chạy được trên laptop nhưng thất bại hoặc mất an toàn khi đưa lên production:

1. **Hardcode Secrets trực tiếp trong mã nguồn (Dòng 17–18):**
   - `develop/app.py`: `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`.
   - **Rủi ro:** Bất kỳ ai có quyền đọc repository (hoặc khi repo public) đều lấy được khóa API và mật khẩu DB; muốn đổi key phải sửa code và build/deploy lại.
   - **Cách bản `production` sửa:** Đọc toàn bộ cấu hình nhạy cảm từ biến môi trường (`os.getenv`) thông qua module `config.py` (`settings`).
2. **Không có Quản lý Cấu hình theo môi trường & bật cứng `DEBUG = True` (Dòng 21–22, 53):**
   - `develop/app.py`: Đặt cứng `DEBUG = True`, `MAX_TOKENS = 500`, và chạy `uvicorn.run(..., reload=True)`.
   - **Rủi ro:** Chế độ `reload=True` theo dõi file liên tục gây tốn CPU/RAM và không ổn định trên production; không thể tách cấu hình giữa `development`, `staging`, `production`.
   - **Cách bản `production` sửa:** Dùng `settings.environment`, `settings.debug` đọc từ biến môi trường, chỉ bật `reload=settings.debug` khi phát triển.
3. **Dùng `print()` thay cho Structured Logging và làm lộ Secret ra log (Dòng 33–38):**
   - `develop/app.py`: Dùng `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`.
   - **Rủi ro:** Lộ trực tiếp API key ra hệ thống thu thập log; log dạng chuỗi tự do không có timestamp chuẩn, mức độ (`level`), hay cấu trúc JSON để lọc/truy vấn trên CloudWatch, Loki, Datadog.
   - **Cách bản `production` sửa (Dòng 28–32, 111–122):** Dùng `logging` định dạng JSON (`json.dumps({"event": "agent_request", ...})`) và tuyệt đối không ghi secret ra log.
4. **Thiếu Health Check (`/health`) và Readiness Check (`/ready`) (Dòng 42–43):**
   - `develop/app.py`: Không có endpoint kiểm tra trạng thái sống/sẵn sàng.
   - **Rủi ro:** Cloud platform (Railway, Render, Cloud Run, Kubernetes) và Load Balancer không biết khi nào process bị treo để tự động restart, hoặc khi nào app chưa nạp xong model/kết nối để ngừng gửi traffic.
   - **Cách bản `production` sửa (Dòng 135–162):** Bổ sung `GET /health` (liveness probe) và `GET /ready` (readiness probe trả `503` khi `not is_ready`).
5. **Thiếu cơ chế Graceful Shutdown khi nhận `SIGTERM`:**
   - `develop/app.py`: Không xử lý tín hiệu `SIGTERM` hay quản lý vòng đời (`lifespan`).
   - **Rủi ro:** Khi platform scale down hoặc rolling deploy, container bị dừng đột ngột làm cắt ngang các request đang xử lý dở (in-flight requests).
   - **Cách bản `production` sửa (Dòng 39–67, 180–189):** Sử dụng `asynccontextmanager` `lifespan` kết hợp `signal.signal(signal.SIGTERM, handle_sigterm)` để đổi cờ `is_ready = False`, hoàn tất request hiện tại rồi mới đóng kết nối.
6. **Bind cứng `host="localhost"` và `port=8000` (Dòng 49–53):**
   - `develop/app.py`: `uvicorn.run("app:app", host="localhost", port=8000, reload=True)`.
   - **Rủi ro:** Bind vào `localhost` (`127.0.0.1`) bên trong Docker container sẽ từ chối mọi kết nối đến từ bên ngoài container; cố định cổng `8000` sẽ lỗi trên các nền tảng PaaS (Railway/Render/Cloud Run) cấp cổng động qua biến môi trường `PORT`.
   - **Cách bản `production` sửa (Dòng 194–198):** Bind `host="0.0.0.0"` và đọc `port=settings.port` từ biến môi trường `PORT`.

---

### Exercise 1.2: Kết quả chạy và gọi thử bản `develop`

Bản `develop` nhận tham số `question` qua query string (`POST /ask?question=Hello`). Kết quả gọi thực tế:

```http
$ curl -i -X POST "http://localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:03:19 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

---

### Exercise 1.3: Bảng so sánh `Develop` vs `Production`

| Feature | Develop (`develop/app.py`) | Production (`production/app.py`) | Tại sao quan trọng trong Production? |
| --- | --- | --- | --- |
| **Config & Secrets** | Hardcode trực tiếp trong code (`OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG=True`) | Đọc từ biến môi trường qua `config.py` (`os.getenv`), có `.env.example` | Tuân thủ 12-Factor App: tách biệt code và config, không làm lộ secret trên Git, dùng chung 1 Docker image cho cả Dev/Staging/Prod. |
| **Network Binding** | Cố định `host="localhost"`, `port=8000` | `host="0.0.0.0"`, `port` đọc từ biến môi trường `PORT` | Trong container, phải bind `0.0.0.0` mới nhận được traffic qua network namespace; các nền tảng cloud luôn cấp cổng động qua biến `PORT`. |
| **Health & Readiness Check** | Không có (`❌`) | Có `GET /health` (liveness) và `GET /ready` (readiness trả `503` khi chưa sẵn sàng) | Giúp orchestrator tự động restart container khi bị treo (`/health`) và giúp Load Balancer chỉ định tuyến traffic tới instance đã sẵn sàng (`/ready`). |
| **Logging** | Dùng `print()` dạng text tự do, in cả API key ra màn hình | Structured JSON logging (`logging` + `json.dumps`), không log secret | Log JSON dễ dàng được parse, index, lọc và cảnh báo tự động trên hệ thống tập trung (ELK, Loki, CloudWatch) mà không rò rỉ dữ liệu nhạy cảm. |
| **Shutdown** | Tắt đột ngột, cắt ngang request đang chạy | Graceful shutdown qua `lifespan` + bắt tín hiệu `SIGTERM` | Khi rolling update hoặc scale down, instance ngừng nhận request mới nhưng vẫn xử lý xong các request đang chạy dở, đảm bảo zero-downtime cho người dùng. |
| **Input & CORS** | Nhận query param thô, không cấu hình CORS | Validate JSON body (`422` khi thiếu `question`), cấu hình `CORSMiddleware` theo `allowed_origins` | Ngăn chặn truy cập trái phép từ trình duyệt ở domain lạ và trả mã lỗi HTTP chuẩn rõ ràng khi dữ liệu đầu vào không hợp lệ. |

---

## Part 2: Docker Containerization (8 điểm)

### Exercise 2.1: Phân tích `02-docker/develop/Dockerfile`

1. **Base image là gì?**
   - `python:3.11` — đây là image Debian đầy đủ kèm Python 3.11, chứa sẵn cả trình biên dịch C/C++ (`gcc`, `g++`), thư viện hệ thống và công cụ build nên dung lượng rất lớn (> 1 GB).
2. **Working directory là gì?**
   - `/app` (được thiết lập bởi lệnh `WORKDIR /app`). Mọi lệnh `COPY`, `RUN`, `CMD` phía sau đều thực thi tại `/app`.
3. **Tại sao `COPY requirements.txt` đứng trước `COPY app.py`?**
   - Để tối ưu **Docker Layer Caching**. Docker lưu cache theo từng lệnh (layer) từ trên xuống dưới; khi một layer thay đổi, toàn bộ các layer bên dưới nó phải chạy lại. Vì mã nguồn (`app.py`) thay đổi thường xuyên còn danh sách thư viện (`requirements.txt`) ít thay đổi, việc copy `requirements.txt` và chạy `pip install` trước giúp Docker tái sử dụng lại layer cài đặt thư viện từ cache khi chỉ sửa code, rút ngắn thời gian build từ hàng phút xuống vài giây.
4. **`CMD` vs `ENTRYPOINT` khác nhau thế nào?**
   - `ENTRYPOINT` xác định chương trình thực thi chính của container (luôn chạy; đối số truyền thêm khi `docker run <image> <args>` sẽ được nối vào làm tham số của `ENTRYPOINT`).
   - `CMD` khai báo lệnh mặc định (hoặc tham số mặc định cho `ENTRYPOINT`) và sẽ **bị ghi đè hoàn toàn** nếu người dùng truyền một lệnh khác ở cuối `docker run <image> <other_command>`.

---

### Exercise 2.2 & 2.3: Multi-stage Build & So sánh kích thước Image thực tế

#### Phân tích Multi-stage Dockerfile (`02-docker/production/Dockerfile`):
- **Stage 1 (`FROM python:3.11-slim AS builder`):** Cài đặt các công cụ biên dịch nặng (`gcc`, `libpq-dev`) và chạy `pip install --no-cache-dir --user -r requirements.txt` để cài toàn bộ thư viện Python vào `/root/.local`.
- **Stage 2 (`FROM python:3.11-slim AS runtime`):** Khởi tạo từ base `python:3.11-slim` sạch, tạo user không có quyền root (`appuser`), chỉ copy thư mục thư viện đã biên dịch (`COPY --from=builder /root/.local /home/appuser/.local`) cùng source code, thiết lập `USER appuser`, `HEALTHCHECK`, và chạy `uvicorn` với 2 workers.
- **Tại sao image nhỏ hơn nhiều?** Vì toàn bộ trình biên dịch (`gcc`, `binutils`, `cpp`), header files (`libpq-dev`) và bộ đệm cài đặt ở Stage 1 bị bỏ lại hoàn toàn, cộng thêm việc sử dụng base image `python:3.11-slim` thay vì `python:3.11` đầy đủ.

#### Kết quả đo dung lượng Image thực tế trên máy:

```text
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
$ docker build -f 02-docker/production/Dockerfile -t my-agent:advanced .
$ docker images my-agent --format "table {{.Repository}}:{{.Tag}}\t{{.Size}}"
REPOSITORY:TAG      SIZE
my-agent:advanced   240MB
my-agent:develop    1.67GB

$ docker image inspect my-agent:develop my-agent:advanced --format "{{.RepoTags}}: {{.Size}} bytes"
[my-agent:develop]: 426320088 bytes
[my-agent:advanced]: 57409063 bytes
```

- **Develop (`my-agent:develop`):** `1.67 GB` (~`1670 MB` theo `docker images`; `426.32 MB` / `406.57 MiB` theo `docker image inspect`).
- **Production (`my-agent:advanced`):** `240 MB` (theo `docker images`; `57.41 MB` / `54.75 MiB` theo `docker image inspect`).
- **Chênh lệch (% giảm):**
  - Theo kích thước `docker images`: giảm từ `1670 MB` xuống `240 MB` → **giảm 1430 MB (85.63%)**.
  - Theo kích thước `docker image inspect`: giảm từ `426.32 MB` xuống `57.41 MB` → **giảm 368.91 MB (86.53%)**.

---

### Exercise 2.4: Sơ đồ kiến trúc Docker Compose Stack (`02-docker/production/docker-compose.yml`)

```text
                        ┌──────────────────────────────────────────────────────┐
                        │           Docker Bridge Network: internal            │
                        │                                                      │
  Client (Host)         │   ┌─────────────────┐          ┌─────────────────┐   │
  http://localhost ───► │   │  nginx:alpine   │  :8000   │      agent      │   │
       (Port 80/443)    │   │ (Reverse Proxy) │ ───────► │ (FastAPI/Uvicorn│   │
                        │   └─────────────────┘          │   2 workers)    │   │
                        │                                └────────┬────────┘   │
                        │                                         │            │
                        │                        ┌────────────────┴──────┐     │
                        │                        ▼ (:6379)               ▼ (:6333)
                        │               ┌─────────────────┐     ┌──────────────┴──┐
                        │               │ redis:7-alpine  │     │  qdrant:v1.9.0  │
                        │               │ (Cache/Limiter) │     │   (Vector DB)   │
                        │               └────────┬────────┘     └────────┬────────┘
                        └────────────────────────┼───────────────────────┼─────┘
                                                 ▼                       ▼
                                        Volume: redis_data      Volume: qdrant_data
```

- **Các services được khởi tạo:**
  1. `nginx`: Reverse proxy & Load balancer, là service duy nhất mở cổng ra máy host (`80:80`, `443:443`).
  2. `agent`: Ứng dụng FastAPI build từ stage `runtime` của `02-docker/production/Dockerfile`, không mở port trực tiếp ra host mà chỉ nhận request từ `nginx` qua cổng nội bộ `8000`.
  3. `redis`: In-memory store (`redis:7-alpine`) phục vụ session cache & rate limiting, lưu dữ liệu bền vững qua volume `redis_data`.
  4. `qdrant`: Vector database (`qdrant/qdrant:v1.9.0`) phục vụ RAG, lưu dữ liệu qua volume `qdrant_data`.
- **Cách giao tiếp:** Tất cả cùng nối vào mạng bridge `internal` và gọi nhau bằng tên service thông qua Docker DNS nội bộ (`http://agent:8000`, `redis://redis:6379/0`, `http://qdrant:6333`). `agent` chỉ khởi động sau khi `redis` và `qdrant` đều đạt trạng thái `service_healthy`.

---

## Part 3: Cloud Deployment (8 điểm)

### Exercise 3.1 / 3.2: Deploy Agent Part 6 & So sánh `railway.toml` vs `render.yaml`

- **Public URL đã deploy (Railway):** https://agent-production-ba85a638.up.railway.app
- **Thư mục triển khai:** `06-lab-complete/` (chi tiết URL public, biến môi trường và 4 lệnh kiểm tra nằm trong [DEPLOYMENT.md](DEPLOYMENT.md)).
- **Screenshots:** [screenshots/dashboard.png](screenshots/dashboard.png), [screenshots/running.png](screenshots/running.png), [screenshots/test.png](screenshots/test.png).
- **So sánh chi tiết `railway.toml` và `render.yaml`:**

| Tiêu chí | `railway.toml` (Railway) | `render.yaml` (Render Blueprint) | Vì sao có sự khác biệt này? |
| --- | --- | --- | --- |
| **Định dạng & Phạm vi** | File TOML cấu hình build & deploy cho **1 service** tại thư mục hiện tại | File YAML (Infrastructure-as-Code Blueprint) khai báo **nhiều services** (cả Web Service lẫn Redis) trong cùng 1 file | Railway quản lý đa dịch vụ (App + Redis plugin) trên Canvas/Project thông qua CLI hoặc Dashboard, còn Render Blueprint hướng tới khai báo toàn bộ hạ tầng (web + database/redis) trong một file IaC duy nhất. |
| **Cơ chế Build** | `[build] builder = "DOCKERFILE"` (hoặc `"NIXPACKS"` / `"RAILPACK"`) | `runtime: docker` (hoặc `runtime: python` kèm `buildCommand`) | Railway ưu tiên tự động nhận diện bằng Nixpacks/Dockerfile, trong khi Render yêu cầu chỉ định rõ `type: web` và `runtime`. |
| **Health Check** | `[deploy] healthcheckPath = "/health"` và `healthcheckTimeout = 30` | `healthCheckPath: /health` | Cả hai đều dùng endpoint liveness `/health` để xác nhận bản deploy mới thành công trước khi chuyển traffic sang (zero-downtime deploy). |
| **Quản lý Biến môi trường & Secret** | Không khai báo secret trong `railway.toml`; đặt qua CLI (`railway variables set`) hoặc Dashboard | Khai báo danh sách `envVars` ngay trong `render.yaml`; với secret dùng `generateValue: true` hoặc `sync: false`, và nối Redis qua `fromService` | Render Blueprint cho phép tự động sinh khóa ngẫu nhiên (`generateValue: true`) hoặc liên kết chuỗi kết nối nội bộ (`fromService.property: connectionString`) ngay khi khởi tạo stack từ GitHub. |

---

### Exercise 3.3: Phân tích Pipeline CI/CD trên GCP Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Đọc [cloudbuild.yaml](03-cloud-deployment/production-cloud-run/cloudbuild.yaml) và [service.yaml](03-cloud-deployment/production-cloud-run/service.yaml), pipeline CI/CD tự động khi có commit lên nhánh `main` đi qua **4 bước tuần tự**:
1. **`test` (`python:3.11-slim`):** Cài đặt dependencies từ `requirements.txt` + `pytest` và chạy toàn bộ bộ kiểm thử `pytest tests/ -v --tb=short`; nếu test lỗi thì dừng pipeline ngay, không build image.
2. **`build` (`gcr.io/cloud-builders/docker`, chờ `test`):** Build Docker image gắn đồng thời 2 tag (`:$COMMIT_SHA` để truy vết chính xác phiên bản code và `:latest`), tận dụng `--cache-from` từ image `:latest` trước đó để tăng tốc build.
3. **`push` (chờ `build`):** Đẩy tất cả các tag của image vừa build lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy` (`gcr.io/cloud-builders/gcloud`, chờ `push`):** Triển khai image `:$COMMIT_SHA` lên **Cloud Run** (serverless Knative theo cấu hình tương ứng trong `service.yaml`) tại region `asia-southeast1` với cơ chế tự động co giãn `min-instances=1` (tránh cold start) đến `max-instances=10`, giới hạn `containerConcurrency=80`, cấp `512Mi` RAM / `1 CPU`, lấy secret an toàn từ **Google Secret Manager** (`--set-secrets=OPENAI_API_KEY=openai-key:latest`), và giám sát bằng `startupProbe` (`/ready`) cùng `livenessProbe` (`/health`).

---

## Part 4: API Security (8 điểm)

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

1. **API key được kiểm tra ở đâu?**
   - Tại hàm dependency `verify_api_key(api_key: str = Security(api_key_header))` (dòng 39–54) sử dụng `APIKeyHeader(name="X-API-Key", auto_error=False)`, được gắn vào endpoint `POST /ask` qua `_key: str = Depends(verify_api_key)`.
2. **Điều gì xảy ra nếu thiếu hoặc sai key?**
   - Nếu thiếu header `X-API-Key` → trả về **`HTTP 401 Unauthorized`** (`Missing API key`).
   - Nếu gửi sai giá trị key → trả về **`HTTP 403 Forbidden`** (`Invalid API key`, hoặc `401` trong quy ước hợp đồng Part 6).
3. **Làm sao rotate (xoay vòng) key mà không gây downtime?**
   - Lưu danh sách các key hợp lệ trong biến môi trường (ví dụ `AGENT_API_KEYS=new-key,old-key`) hoặc trong Redis có gắn TTL cho key cũ. Khi xoay vòng: thêm `new-key` vào hệ thống (cả 2 key cùng hợp lệ trong thời gian chuyển giao), cập nhật client sang `new-key`, theo dõi log đến khi không còn traffic dùng `old-key` thì thu hồi `old-key`.

#### Kết quả test thực tế với `curl -i` (Bản `develop` với `AGENT_API_KEY=secret-key-123`):

```http
# 1. Không có API Key -> 401 Unauthorized
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 08:03:21 GMT
server: uvicorn
content-length: 67
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

# 2. Có API Key hợp lệ -> 200 OK
$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:03:22 GMT
server: uvicorn
content-length: 122
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

---

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

1. **Phân tích `rate_limiter.py`:**
   - **Thuật toán sử dụng:** **Sliding Window Counter** (cửa sổ trượt 60 giây). Mỗi `user_id` có một hàng đợi `deque` lưu các mốc thời gian (`timestamp`) của request; mỗi khi có request mới, các mốc cũ hơn `now - 60` bị loại bỏ khỏi đầu `deque` (`popleft()`).
   - **Giới hạn:** Tài khoản role `user` (`student`) giới hạn **10 requests / phút** (`rate_limiter_user = RateLimiter(max_requests=10, window_seconds=60)`).
   - **Làm sao nâng giới hạn / bypass cho Admin?** Trong `04-api-gateway/production/app.py` (dòng 141), hệ thống đọc trường `role` từ payload của JWT token đã xác thực chữ ký: `limiter = rate_limiter_admin if role == "admin" else rate_limiter_user`, cho phép `admin` (`teacher`) có ngưỡng riêng biệt **100 requests / phút** (hoặc bỏ qua bước gọi `limiter.check` nếu muốn không giới hạn).

2. **Kết quả test thực tế với `curl -i` (`401` / `200` / `429`, đã che JWT token):**

```http
# 1. Gọi /ask khi chưa có JWT token -> 401 Unauthorized
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 401 Unauthorized
date: Thu, 26 Nov 2026 08:03:24 GMT
server: uvicorn
www-authenticate: Bearer
content-length: 76
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

# 2. Đăng nhập POST /auth/token (tài khoản student / demo123) và gọi /ask (Request #1) -> 200 OK
$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <REDACTED_JWT_TOKEN>" -H "Content-Type: application/json" -d '{"question": "Test 1"}'
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:03:25 GMT
server: uvicorn
content-length: 179
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Test 1","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":9,"budget_remaining_usd":1.6e-05}}

# 3. Vòng lặp gọi liên tiếp vượt 10 requests/phút (Request #11) -> 429 Too Many Requests
$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <REDACTED_JWT_TOKEN>" -H "Content-Type: application/json" -d '{"question": "Test 11"}'
HTTP/1.1 429 Too Many Requests
date: Thu, 26 Nov 2026 08:03:30 GMT
server: uvicorn
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795680271
retry-after: 55
content-length: 98
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":55}}
```

---

### Exercise 4.4: Cách triển khai Cost Guard với Redis

- **Vì sao cần cả Rate Limit lẫn Cost Guard?**
  - **Rate Limit** bảo vệ **tốc độ truy cập & tài nguyên hạ tầng** (số request/phút).
  - **Cost Guard** bảo vệ **ngân sách tài chính** (số tiền USD tiêu tốn cho LLM). Một user có thể chỉ gửi 5 request/phút (không vi phạm rate limit), nhưng mỗi request đính kèm prompt dài hàng chục nghìn token hoặc gọi model đắt tiền, làm cạn ngân sách nếu không có Cost Guard.
- **Cách thiết kế Cost Guard lưu trên Redis (áp dụng trong Part 6 `06-lab-complete/app/cost_guard.py`):**
  1. Tạo khóa Redis theo ngày/tháng (ví dụ `cost:daily:<YYYY-MM-DD>:<api_key>`).
  2. **Trước khi gọi LLM (`check_budget`):** Đọc tổng chi phí hiện tại từ Redis (`float(r.get(key) or 0.0)`). Nếu `spent >= DAILY_BUDGET_USD`, chặn ngay lập tức và trả về **`HTTP 402 Payment Required`**.
  3. **Sau khi gọi LLM (`record_cost`):** Tính chi phí của request dựa trên số token đầu vào và đầu ra:
     $$\text{cost} = \frac{\text{input\_tokens}}{1000} \times 0.00015 + \frac{\text{output\_tokens}}{1000} \times 0.0006$$
     Sau đó cộng dồn nguyên tử vào Redis bằng lệnh `r.incrbyfloat(key, cost)` và đặt `r.expire(key, 32 * 24 * 3600)` để tự động giải phóng bộ nhớ sau chu kỳ.

---

## Part 5: Scaling & Reliability (8 điểm)

### Exercise 5.1 & 5.2: Health Check (`/health`) vs Readiness Check (`/ready`) & Graceful Shutdown

1. **Sự khác biệt giữa Liveness (`/health`) và Readiness (`/ready`):**
   - **Liveness Probe (`GET /health`):** Trả lời câu hỏi *"Process của container còn sống và phản hồi không?"*. Endpoint này **luôn trả 200** miễn là event loop của web server còn chạy (không phụ thuộc vào Redis hay DB bên ngoài). Nếu `/health` thất bại, nền tảng sẽ **kill và restart container**.
   - **Readiness Probe (`GET /ready`):** Trả lời câu hỏi *"Instance này có đủ điều kiện để xử lý request ngay bây giờ không?"*. Endpoint này thực hiện `r.ping()` tới Redis; nếu mất kết nối Redis thì trả về **`HTTP 503 Service Unavailable`**. Khi thấy `503`, Load Balancer sẽ **tạm ngừng gửi request mới** vào instance đó nhưng **không restart container** (vì lỗi nằm ở Redis, việc restart hàng loạt container agent chỉ gây ra hiệu ứng dây chuyền *cascading failure*).
2. **Graceful Shutdown khi nhận `SIGTERM`:**
   - Khi chạy `docker stop` hoặc cập nhật phiên bản mới, hệ điều hành gửi tín hiệu `SIGTERM` cho PID 1 (`uvicorn`). Tiến trình sẽ ngừng nhận kết nối mới, chờ các request đang chạy dở (in-flight) xử lý xong và trả về `200 OK`, đóng các kết nối trong `lifespan`, rồi mới thoát với `exit code 0`. Nếu tự gắn `signal.signal(signal.SIGTERM, handler)` để ghi log, bắt buộc phải gọi tiếp handler gốc của `uvicorn` để quá trình tắt diễn ra bình thường.

---

### Exercise 5.3, 5.4 & 5.5: Stateless Design & Kiểm thử Load Balancing 3 Instances

- **Tại sao lưu state trong RAM bị hỏng khi scale nhiều instance?**
  - Khi chạy 3 instance (`agent-1`, `agent-2`, `agent-3`) phía sau Nginx Load Balancer (phân tải theo thuật toán Round-Robin), mỗi container có không gian bộ nhớ RAM hoàn toàn tách biệt. Nếu lưu `conversation_history` trong một `dict` ở RAM của `agent-1`, thì tới lượt câu hỏi số 2 Nginx đẩy sang `agent-2`, `agent-2` sẽ không tìm thấy lịch sử hội thoại của user. Khi chuyển toàn bộ session/history sang **Redis**, cả 3 instance đều trở thành **stateless** và đọc/ghi chung một nguồn trạng thái nhất quán.

#### Kết quả chạy thực tế `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py`:

```text
============================================================
Stateless Scaling Demo
============================================================

Session ID: 81f8a6ef-5dda-4672-97e8-ee3a679b2d36

Request 1: [instance-ac570e]
  Q: What is Docker?
  A: Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!...

Request 2: [instance-a907e5]
  Q: Why do we need containers?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

Request 3: [instance-05e3f4]
  Q: What is Kubernetes?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

Request 4: [instance-ac570e]
  Q: How does load balancing work?
  A: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé....

Request 5: [instance-a907e5]
  Q: What is Redis used for?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

------------------------------------------------------------
Total requests: 5
Instances used: {'instance-05e3f4', 'instance-ac570e', 'instance-a907e5'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  [user]: Why do we need containers?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...
  [user]: What is Kubernetes?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...
  [user]: How does load balancing work?...
  [assistant]: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đ...
  [user]: What is Redis used for?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...

✅ Session history preserved across all instances via Redis!
```

**Giải thích kết quả:** 5 câu hỏi liên tiếp trong cùng một phiên (`81f8a6ef-5dda-4672-97e8-ee3a679b2d36`) đã được Nginx chia xoay vòng qua cả 3 instance (`instance-ac570e`, `instance-a907e5`, `instance-05e3f4`). Khi truy vấn lại `GET /chat/{session_id}/history`, toàn bộ 10 bản ghi (5 câu hỏi của user + 5 câu trả lời của assistant) đều được bảo toàn nguyên vẹn nhờ lưu trữ tập trung trong Redis.

---

## Part 6: Kết quả chấm tự động `check_production_ready.py` (`PASS 12/12`)

Dưới đây là kết quả chạy bản đầy đủ của `python check_production_ready.py` trong `06-lab-complete/` trên môi trường Linux (`posix`) có kết nối Docker:

```text
🔎 Kiểm tra /workspace/06-lab-complete
  ⏳ Kiểm tra tĩnh: file, Dockerfile, compose, config, code...
  ⏳ Chuẩn bị Redis cho bài test stateless...
  ⏳ Khởi động agent: uvicorn app.main:app --workers 2 (Redis: container redis:7-alpine tạm thời)
  ⏳ Restart agent để kiểm tra stateless...
  ⏳ Kiểm tra readiness khi Redis mất kết nối...
  ⏳ Kiểm tra cost guard (budget ≈ 0)...
  ⏳ Kiểm tra graceful shutdown (SIGTERM)...
  ⏳ Build Docker image prod-check:d584f857 (Docker 29.1.3) — lần đầu có thể mất vài phút...

================================================================
  Production Readiness Check — Day 14 Lab
================================================================

✅ 1. Dockerfile (multi-stage, < 500 MB)
     ✅ Dockerfile tồn tại
     ✅ requirements.txt tồn tại
     ✅ Multi-stage build (≥ 2 lệnh FROM)
     ✅ Base image gọn (slim / alpine / distroless) — stage cuối dùng python:3.11-slim
     ✅ Chạy bằng user non-root
     ✅ Có HEALTHCHECK
     ✅ Docker: build image thành công — 2s
     ✅ Docker: image < 500 MB — 69 MB
     ✅ Docker: container chạy được, GET /health → 200

✅ 2. docker-compose.yml (agent + redis)
     ✅ docker-compose.yml tồn tại
     ✅ Có service agent (build từ Dockerfile) + redis — services: agent, redis — đọc bằng PyYAML
     ✅ Service agent kết nối redis (REDIS_URL + depends_on)

✅ 3. .dockerignore
     ✅ .dockerignore tồn tại và có nội dung
     ✅ .dockerignore loại trừ .env (secrets)
     ✅ .dockerignore loại trừ __pycache__, venv

✅ 4. Health check endpoint (GET /health)
     ✅ Code có route /health
     ✅ Khi chạy: GET /health → 200 — uvicorn --workers 2

✅ 5. Readiness endpoint (GET /ready)
     ✅ Code có route /ready
     ✅ Khi chạy: GET /ready → 200
     ✅ Khi chạy: Redis mất kết nối → /ready 503 (còn /health vẫn 200)

✅ 6. API Key authentication
     ✅ Code đọc header X-API-Key
     ✅ Khi chạy: thiếu / sai API key → 401
     ✅ Khi chạy: API key đúng → 200

✅ 7. Rate limiting
     ✅ Code trả HTTP 429 khi vượt giới hạn
     ✅ Khi chạy: vượt giới hạn → 429 — 429 sau 5 request thành công (RATE_LIMIT_PER_MINUTE=5)
     ✅ Khi chạy: state nằm trong Redis — restart agent vẫn bị 429

✅ 8. Cost guard
     ✅ Code trả HTTP 402 khi hết budget
     ✅ Khi chạy: hết budget → 402 — 402 ở request thứ 2

✅ 9. Config từ environment variables
     ✅ app/config.py đọc biến môi trường
     ✅ .env.example liệt kê đủ biến cấu hình
     ✅ .env nằm trong .gitignore
     ✅ Không hard-code secret trong code
     ✅ Khi chạy: agent dùng AGENT_API_KEY và RATE_LIMIT_PER_MINUTE từ env

✅ 10. Structured logging
     ✅ Code ghi log dạng JSON
     ✅ Khi chạy: mọi dòng log của app là JSON hợp lệ — 7 dòng JSON

✅ 11. Graceful shutdown
     ✅ Code xử lý SIGTERM / lifespan shutdown
     ✅ Khi chạy: SIGTERM lúc đang có request → request vẫn 200, process tự thoát — exit code 0
     ✅ Docker: `docker stop` tắt êm (exit code 0, < 10s) — exit code 0, 0.9s

✅ 12. Public URL ready (Railway / Render config)
     ✅ Có railway.toml hoặc render.yaml (không chỉ toàn comment)
     ✅ railway.toml: builder + healthcheckPath = "/health"
     ✅ render.yaml: web service + healthCheckPath /health
     ✅ render.yaml: secret không ghi thẳng giá trị (generateValue / sync: false)
     ✅ App lắng nghe theo biến PORT do platform cấp

================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## AI Log (Nhật ký sử dụng AI theo `RULES.md`)

| Thời điểm / Hạng mục | Đã hỏi / Yêu cầu AI gì? | Nội dung AI gợi ý / cung cấp | Cách tự chỉnh sửa và kiểm tra xác minh trên máy |
| --- | --- | --- | --- |
| **1. Phân tích đề bài & lộ trình K5** | Yêu cầu giải thích các lưu ý riêng của lớp K5 trong `README.md`, `CHECKPOINTS.md`, `RUBRIC.md`. | AI tổng hợp danh sách 12 tiêu chí của Part 6, các điểm khác biệt về port/endpoint ở Part 1, 2, 4, 5 và danh sách file nộp ở Part 7. | Đối chiếu trực tiếp với `SUBMISSION.md` và `RUBRIC.md` để đảm bảo đúng cấu trúc thư mục nộp bài. |
| **2. Thực nghiệm Part 1, 2, 4, 5** | Nhờ gợi ý cách tổng hợp nhanh các anti-patterns ở Part 1, giải thích multi-stage Dockerfile ở Part 2, JWT/Rate limit/Cost guard ở Part 4 và Stateless Redis ở Part 5. | AI gợi ý cấu trúc giải thích theo nguyên lý 12-Factor App, cơ chế Layer Cache và phân biệt Liveness vs Readiness. | Tự chạy lệnh `docker build` cho `my-agent:develop` (1.67 GB) và `my-agent:advanced` (240 MB), chạy server Part 1 & Part 4 để lấy đúng mã `401`/`200`/`429`, và chạy `docker compose -p k5-day14-scaling` với `test_stateless.py` để ghi nhận kết quả thực tế. |
| **3. Hoàn thiện mã nguồn Part 6 (`06-lab-complete/`)** | Yêu cầu gợi ý cách triển khai sliding window rate limiter bằng Redis Sorted Set (`ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`), Cost Guard (`INCRBYFLOAT`), `JsonFormatter` và multi-stage Dockerfile non-root. | AI cung cấp mẫu code cho `app/config.py`, `app/redis_client.py`, `app/auth.py`, `app/rate_limiter.py`, `app/cost_guard.py`, `app/main.py`, `Dockerfile`, `docker-compose.yml`, `railway.toml`, `render.yaml`. | Chạy kiểm tra tự động `python check_production_ready.py` trong môi trường Linux (`posix`) kết nối Docker daemon; xác nhận pass toàn bộ **43/43 checks (`PASS 12/12`)**, image nặng `69 MB` (< 500 MB) và `docker stop` thoát với `exit code 0` trong `0.9s`. |
| **4. Part 7 — Benchmark & Observability** | Hỏi cách bổ sung metric `Histogram` đo độ dài câu hỏi (`agent_question_length_chars`) và cách bổ sung 2 mục `KNOWLEDGE_BASE` bị thiếu cho câu `scaling-03` (Kubernetes HPA) và `security-02` (JWT vs API Key). | AI hướng dẫn khởi tạo `Histogram("agent_question_length_chars", ...)` để tránh bùng nổ cardinality và gợi ý 2 đoạn văn bản kiến thức về HPA và JWT trong `utils/mock_llm.py`. | Tự chạy `load_test.py` ở 4 mức concurrency + 3 mức `MOCK_SLOW_RATE`, chạy `run_eval.py` xác nhận accuracy tăng từ `91.3% (21/23)` lên `100.0% (23/23)` với `0 regression`, và chạy Locust headless trên stack Docker `k5-day14-observability` để thu thập số liệu JSON/CSV thực tế. |
