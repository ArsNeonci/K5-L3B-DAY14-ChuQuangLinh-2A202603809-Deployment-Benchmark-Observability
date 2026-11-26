# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây được trích xuất trực tiếp từ các file report JSON trong `reports/`, file CSV của Locust trong `benchmark-results/` và ảnh chụp màn hình trong `screenshots/`.

**Họ tên:** Chu Quang Linh — MSSV: `2A202603809`  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows 11 + WSL2 (`docker-desktop`), Python 3.12.6, Docker 29.1.3 & Docker Compose v2.40.3

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | `< 500 ms` | Với pipeline RAG + LLM (`v2`), thời gian xử lý cơ bản gồm ~20ms retrieval + ~150–180ms LLM call (~200ms). Đặt ngưỡng p95 `< 500 ms` đảm bảo 95% người dùng nhận phản hồi mượt mà, đồng thời chừa biên độ an toàn trước ngưỡng cảnh báo `AgentHighLatencyP95` (`> 1000 ms`). |
| Error rate `/ask` | `< 2.0 %` | Tương ứng Error Budget `2.0%` (tỉ lệ thành công `≥ 98.0%`). Ngưỡng này đủ bao dung cho tỉ lệ lỗi ngẫu nhiên ~1% từ upstream LLM (`MOCK_ERROR_RATE=0.01`) để tránh báo động giả (alert fatigue), nhưng vẫn chặt hơn ngưỡng alert khẩn cấp `AgentHighErrorRate` (`> 5.0%`). |
| Accuracy trên golden dataset | `≥ 85 %` (`100 %` sau khi sửa KB, `0` regression) | Đảm bảo chất lượng câu trả lời RAG trên bộ 23 câu hỏi chuẩn không bị suy giảm sau mỗi thay đổi prompt/retrieval trước khi cho phép merge trong CI/CD. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

*(Số liệu trích xuất từ `reports/load_v2_c1.json`, `reports/load_v2_c10.json`, `reports/load_v2_c50.json`, `reports/load_v2_c100.json` với `--requests 300`)*

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO (`p95 ≤ 500ms`, `err ≤ 2%`) |
|---|---:|---:|---:|---:|---:|---|
| 1 | 4.30 | 200.6 | 234.6 | 1695.0 | 1.67% (`5/300`) | ✅ PASS |
| 10 | 35.04 | 197.6 | 461.7 | 1697.0 | 0.67% (`2/300`) | ✅ PASS |
| 50 | 93.73 | 208.4 | 523.3 | 1708.0 | 1.00% (`3/300`) | ❌ FAIL (`p95 > 500ms`) |
| 100 | 57.25 | 650.4 | 4263.4 | 4600.7 | 0.33% (`1/300`) | ❌ FAIL (`p95 > 500ms`) |

**Nhận xét:** RPS **không** tăng tuyến tính theo concurrency:
- Khi tăng concurrency từ `1 → 10` (gấp 10 lần), RPS tăng mạnh từ `4.30 → 35.04 req/s` (~8.15 lần) và từ `10 → 50` (gấp 5 lần) RPS đạt đỉnh `93.73 req/s` vì hàm `generate()` dùng `asyncio.sleep()` (non-blocking I/O), cho phép event loop của 1 process Uvicorn tận dụng thời gian chờ I/O để xử lý song song nhiều request.
- Tuy nhiên, khi đẩy concurrency lên `100`, RPS không những không tăng mà còn **tụt xuống `57.25 req/s`**, trong khi `p50` nhảy lên `650.4 ms` và `p95` vọt lên **`4263.4 ms`**. Nguyên nhân là do tranh chấp tài nguyên trên một single-worker event loop + chi phí lập lịch coroutine/socket queuing khi có 100 kết nối dồn vào cùng lúc (theo định luật Little's Law $L = \lambda W$ và Amdahl's Law / Universal Scalability Law, khi vượt ngưỡng bão hòa thì thời gian xếp hàng tăng vọt).

---

### 2.2 Tail latency

*(Số liệu trích xuất từ `reports/load_v2_slow_0.json`, `reports/load_v2_slow_0.03.json`, `reports/load_v2_slow_0.1.json` với `--requests 300 --concurrency 20`)*

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---:|---:|---:|
| 0 | 208.9 | 469.0 | 492.4 |
| 0.03 (mặc định) | 274.4 | 509.5 | 1721.1 |
| 0.1 | 390.8 | 1701.9 | 1968.5 |

**Nhận xét:**
- **Chỉ số nhạy nhất với request chậm:** **`p99`** (khi tỷ lệ chậm ở mức nhỏ 3%: từ `492.4 ms` nhảy vọt lên **`1721.1 ms`**, tăng gấp 3.5 lần trong khi `avg` chỉ tăng nhẹ từ `208.9 ms` lên `274.4 ms`). Khi tỷ lệ request chậm tăng lên 10% (`MOCK_SLOW_RATE=0.1` > 5%), cả **`p95`** cũng nhảy vọt lên **`1701.9 ms`** trong khi `avg` mới ở mức `390.8 ms`.
- **Vì sao SLO không nên đặt theo `average`?** Vì giá trị trung bình cộng (`average`) san phẳng các điểm dị biệt và **che giấu hoàn toàn trải nghiệm tồi tệ ở phần đuôi phân phối (tail latency)**. Ở `MOCK_SLOW_RATE=0.1`, nếu đặt SLO `avg < 500ms` thì hệ thống vẫn báo đạt (`390.8 ms`), dù thực tế cứ 10 người dùng thì có 1 người phải chờ gần **2 giây (`1701.9 – 1968.5 ms`)**. Đặt SLO theo `p95` / `p99` bảo vệ trực tiếp nhóm khách hàng gặp độ trễ cao nhất.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

*(Số liệu trích xuất từ `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json` trên bộ 23 câu hỏi `golden_dataset.jsonl`)*

| Chỉ số | Agent v1 (`eval_v1.json`) | Agent v2 (`eval_v2.json`) | Agent v2 sau khi sửa KB (`eval_v2_fixed.json`) |
|---|---:|---:|---:|
| Accuracy | **4.35%** (`1/23`) | **91.30%** (`21/23`) | **100.00%** (`23/23`) |
| Avg tokens / câu | `57.2` | `109.1` | `113.7` |
| Tổng cost (USD) | `$0.000406` | `$0.000762` | `$0.000790` |
| Cost / câu đúng (USD) | `$0.00040575` | `$0.00003627` | `$0.00003436` |
| Quality gate | ❌ FAIL | ✅ PASS (`≥ 80%`) | ✅ PASS (`100%`, `0` regression) |

**Những câu v2 trả lời sai ban đầu và cách đã sửa:**

| ID | Keyword bị thiếu (`missing_keywords`) | Bạn đã sửa gì |
|---|---|---|
| `security-02` | `["token", "hết hạn", "chữ ký"]` | Thêm mục kiến thức với từ khóa kích hoạt `["jwt"]` vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py`: *"API key là chuỗi bí mật cố định, không tự hết hạn. JWT là token có chữ ký số, chứa thông tin user và thời điểm hết hạn; server xác minh chữ ký mà không cần tra database."* |
| `scaling-03` | `["cpu", "memory", "custom metrics"]` | Thêm mục kiến thức với từ khóa kích hoạt `["hpa", "kubernetes", "autoscal"]` vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py`: *"Kubernetes HPA (Horizontal Pod Autoscaler) scale số pod dựa trên CPU, memory hoặc custom metrics như RPS hay độ dài hàng đợi."* |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
- **Chi phí trên mỗi request vs Chi phí trên mỗi câu đúng:** Agent `v2` có thêm bước truy xuất tài liệu (RAG retrieval) ghép context vào prompt nên tốn lượng token trung bình cao gần gấp đôi `v1` (`109.1`–`113.7` tokens/câu so với `57.2` tokens/câu; tổng cost `$0.000790` so với `$0.000406`) và latency `p50` tăng nhẹ thêm ~25–45 ms (cho bước `search_knowledge_base`).
- Tuy nhiên, `v1` hầu như trả lời chung chung vô dụng (`Accuracy = 4.35%`, chỉ đúng 1/23 câu), khiến chi phí thực tế cho **mỗi câu trả lời đúng** của `v1` lên tới **`$0.00040575`**. Ngược lại, `v2` (sau khi sửa KB) đạt **`100%` (23/23)** nên chi phí cho mỗi câu trả lời đúng chỉ còn **`$0.00003436` — rẻ hơn gấp ~11.8 lần** so với `v1`!
- **Cách dùng Exit Code của `run_eval.py` làm Quality Gate trong CI:** Script `run_eval.py` trả về `exit code 0` khi `accuracy >= --min-accuracy` và `not regressions`, ngược lại trả về `exit code 1`. Trong GitHub Actions (đã cấu hình tại [.github/workflows/eval.yml](.github/workflows/eval.yml)), khi một step nhận `exit code 1`, workflow sẽ fail ngay lập tức và chặn không cho merge Pull Request bị regression.

---

## 4. Observability stack (production)

### 4.1 Screenshot & Trả lời câu hỏi Exercise 7.1, 7.4

- [x] Dashboard Grafana khi đang có tải: [screenshots/grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger: [screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger: [screenshots/jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ≥ 2 alert đang **firing**: [screenshots/prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png)

**Trả lời câu hỏi Exercise 7.1 & 7.4:**
1. **Ví dụ 3 loại metric trong `/metrics`:**
   - **Counter (chỉ tăng):** `http_requests_total{method="POST",route="/ask",status="200"} 1.0`, `llm_tokens_total{model="mock-llm-small",type="input"} 91.0`, `llm_cost_usd_total{model="mock-llm-small"} 4.665e-05`.
   - **Gauge (tăng/giảm tùy thời điểm):** `agent_in_flight_requests 0.0`, `agent_info{model="mock-llm-small",version="v2"} 1.0`.
   - **Histogram (chia theo các bucket `_bucket`, kèm `_count` và `_sum`):** `http_request_duration_seconds_bucket{le="0.3",method="POST",route="/ask"} 1.0`, `agent_question_length_chars_bucket{le="50.0"} 1.0`.
2. **Vì sao label `route` trong `observe_requests` phải dùng `route.path` (và gán `"unmatched"` cho URL lạ) thay vì `request.url.path`?**
   - Để ngăn chặn **Cardinality Explosion (bùng nổ số lượng chuỗi thời gian)**. Trong Prometheus, mỗi giá trị label mới tạo ra một time series riêng biệt trong RAM. Nếu dùng `request.url.path` thật khi bị bot quét hàng chục nghìn đường dẫn ngẫu nhiên (`/wp-admin`, `/.env`, `/scan-98123a...`), Prometheus sẽ phải cấp phát hàng chục nghìn time series mới và nhanh chóng cạn sạch bộ nhớ RAM.
3. **Trên Grafana Dashboard (Exercise 7.4):**
   - **Khoảng cách giữa `avg` (~210–230 ms) và `p95`/`p99` (~230 ms / ~1.7 s):** Phản ánh phân phối độ trễ bị lệch phải (right-skewed / bimodal) do có một tỷ lệ nhỏ request rơi vào nhánh tail latency (+1500 ms).
   - **Panel "Requests/s theo instance":** Nginx chia đều lưu lượng xấp xỉ nhau cho các instance theo cơ chế Round-Robin (và tự động cập nhật danh sách IP sau mỗi 10 giây nhờ chỉ thị `resolver 127.0.0.11 valid=10s` + `server agent:8000 resolve`).
   - **Vì sao `input tokens/s` lớn hơn `output tokens/s`?** Vì ở phiên bản `v2` (RAG), mỗi câu hỏi được ghép thêm `SYSTEM_PROMPT` và đoạn tài liệu `context` truy xuất từ `KNOWLEDGE_BASE` trước khi gửi vào LLM, khiến tổng độ dài prompt đầu vào (~90–95 tokens) luôn dài hơn câu trả lời ngắn gọn đầu ra (~45–55 tokens).
   - **`curl -i http://localhost:8080/metrics` trả về gì và vì sao?** Trả về **`HTTP/1.1 404 Not Found`** từ `nginx/1.28.3`. Lý do: trong `nginx/nginx.conf`, khối `location = /metrics { return 404; }` chủ động chặn truy cập `/metrics` từ Internet để không lộ số liệu vận hành nội bộ (tên model, tốc độ chi tiêu, lỗi hệ thống); chỉ có Prometheus nằm trong mạng nội bộ Docker `obs_net` mới scrape trực tiếp `agent:8000/metrics`.

---

### 4.2 Thí nghiệm "phá hệ thống" (Chaos & Alerting)

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| **A** | `MOCK_ERROR_RATE=0.25` (> 5%) | `AgentHighErrorRate` (`severity: critical`) | **87.2 giây** (~1 phút 27 giây: ~15–25s cửa sổ `rate(...[1m])` vượt 5% + `for: 1m`) | Panel **Error rate** (Golden Signals chuyển đỏ) & **Requests/s theo status code** (đường `503` tăng vọt) |
| **B** | `MOCK_SLOW_RATE=0.35` | `AgentHighLatencyP95` (`severity: warning`) | **Pending tại ~20s → Firing sau ~140 giây** (~20s để `histogram_quantile(0.95, rate(...[1m])) > 1s` + `for: 2m`) | Panel **Latency (p95)** (chuyển đỏ `1.63 s`) & **Latency `/ask` — p50 / p95 / p99** |
| **C** | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (`severity: warning`) | **19.1 giây** (khi cửa sổ 5m đã có tải cao và tốc độ đốt tiền vượt `$2/giờ`; hoặc ~135s từ trạng thái nguội do `for: 2m`) | Panel **Cost burn rate (USD/giờ)** (vọt lên > `$7.5/giờ`) & **LLM cost (1h ước tính)** |
| **D** | `docker pause k5-day14-observability-agent-3` | `AgentInstanceDown` (`severity: critical`) | **63.1 giây** (~5s scrape timeout + chu kỳ đánh giá rule + `for: 30s`) | Panel **Instances up** (giảm từ `3` xuống `2`) & **Requests/s theo instance** |
| **E** | `AGENT_VERSION=v1` | **Không có alert nào firing** | Không bao giờ firing | Panel **Retrieval hit ratio** rơi về `0%`, **Tokens/s** (input) giảm và bảng **Phiên bản đang chạy** đổi sang `v1` |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**
- Việc chuyển nhầm từ `v2` (có RAG) về `v1` (không có RAG) không gây lỗi HTTP 5xx, không làm sập container, thậm chí còn làm **latency giảm và chi phí token rẻ hơn**, nên mọi cảnh báo hạ tầng (Latency, Error rate, Up, Cost burn rate) đều xanh.
- Để phát hiện sự cố suy giảm chất lượng âm thầm (silent quality degradation) này trong production, cần kết hợp **3 lớp bảo vệ**:
  1. **Trước khi deploy (CI/CD Quality Gate):** Chạy tự động `eval/run_eval.py` trên bộ Golden Dataset trong pipeline CI; `v1` chỉ đạt `4.35%` (< `85%`) nên sẽ bị chặn ngay từ bước Pull Request.
  2. **Giám sát nghiệp vụ / RAG invariants (Domain Metrics Alert):** Đặt alert trên metric nghiệp vụ như `Retrieval hit ratio` (`sum(rate(agent_retrieval_requests_total{hit="true"}[5m])) / sum(rate(agent_retrieval_requests_total[5m])) < 0.2`) hoặc cảnh báo khi `agent_info{version="v1"} == 1` xuất hiện trên môi trường production.
  3. **Online Evaluation & User Feedback:** Lấy mẫu một phần trăm nhỏ (ví dụ 5%) traffic thực tế để chấm điểm bất đồng bộ bằng **LLM-as-a-Judge**, kết hợp theo dõi tỉ lệ người dùng bấm *Thumbs-down / Regenerate*.

---

### 4.3 Debug bằng trace

Chọn trace chậm nhất tìm được trong Jaeger ([screenshots/jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)):

- `trace_id`: `9e8b7ba7b25e5210c2c6381e0c9621e2`
- Tổng thời gian (`POST /ask`): **`1720.37 ms`** (`1.72 s`)
  - `agent.run`: `1717.30 ms` (`99.82%`)
  - `agent.retrieve_context`: `18.32 ms` (`1.06%`)
  - `chat mock-llm-small`: `1698.82 ms` (`98.75%`)
- Span chiếm nhiều thời gian nhất: **`chat mock-llm-small`** (**`1698.82 ms`**, chiếm **`98.75%`** tổng thời gian xử lý request — chứng tỏ nút thắt cổ chai nằm ở lời gọi LLM upstream chứ không phải ở bước tìm kiếm tài liệu RAG hay framework FastAPI).
- Dòng log JSON tương ứng (trích xuất từ `docker compose -p k5-day14-observability logs agent` theo đúng `trace_id` `9e8b7ba7b25e5210c2c6381e0c9621e2`):

```json
{"ts": "2026-11-26T08:33:35.488592+00:00", "level": "INFO", "service": "observable-agent", "instance": "760457be3d78", "event": "llm_call", "trace_id": "9e8b7ba7b25e5210c2c6381e0c9621e2", "span_id": "ffe9991b79833237", "request_id": "f7e162cec611", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 95, "output_tokens": 55, "cost_usd": 4.7e-05, "llm_ms": 1698.7}
```

*(Ngoài ra, với trace lỗi 503 [screenshots/jaeger-error-trace.png](screenshots/jaeger-error-trace.png) có `trace_id` là `d2acaa155c27382f913a975c34544b0a`, tổng thời gian `115 ms`, span `chat mock-llm-small` mất `89.6 ms` và ghi nhận event `exception` khớp với dòng log JSON:*
```json
{"ts": "2026-11-26T08:32:56.276574+00:00", "level": "INFO", "service": "observable-agent", "instance": "760457be3d78", "event": "llm_error", "trace_id": "d2acaa155c27382f913a975c34544b0a", "span_id": "6794f0e434c685f8", "request_id": "3ba4f5985688", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```
*)*

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

*(Số liệu trích xuất trực tiếp từ [benchmark-results/scale_1_stats.csv](benchmark-results/scale_1_stats.csv) và [benchmark-results/scale_3_stats.csv](benchmark-results/scale_3_stats.csv) — trình bày đầy đủ cả dòng `POST /ask` và dòng `Aggregated`)*

| Số instance | Dòng trong CSV | RPS (`Requests/s`) | p50 (ms) | p95 (ms) | p99 (ms) | Failures (`Failure Count / Request Count`) |
|---|---|---:|---:|---:|---:|---|
| **1 (`scale_1_stats.csv`)** | `POST /ask` | **59.91** | **190** | **260** | **1700** | **136 / 7159** (`1.90%`) |
| **1 (`scale_1_stats.csv`)** | `Aggregated` | **65.65** | **190** | **250** | **1700** | **141 / 7844** (`1.80%`) |
| **3 (`scale_3_stats.csv`)** | `POST /ask` | **60.28** | **190** | **230** | **1700** | **57 / 7202** (`0.79%`) |
| **3 (`scale_3_stats.csv`)** | `Aggregated` | **66.27** | **190** | **220** | **1700** | **57 / 7918** (`0.72%`) |

**Giải thích kết quả:**
1. **Scale từ 1 lên 3 instance có cải thiện gì và vì sao `p50`/`p99`/`RPS` gần như giữ nguyên?**
   - Khi tăng từ 1 lên 3 instance, **`p95` của `/ask` giảm từ `260 ms` xuống `230 ms`** (và `Aggregated p95` giảm từ `250 ms` xuống `220 ms`), số lỗi giảm từ `136` xuống `57` (`0.79%`, xấp xỉ đúng tỷ lệ lỗi ngẫu nhiên 1% `MOCK_ERROR_RATE`), và độ trễ của `GET /health` ở `p95` giảm một nửa từ `12 ms` xuống `6 ms` nhờ giảm tải event loop trên từng container.
   - Tuy nhiên, **`p50` (`190 ms`), `p99` (`1700 ms`) và tổng `RPS` (~66 req/s) gần như không đổi**.
2. **Nút thắt cổ chai (Bottleneck) thực sự nằm ở đâu?**
   - **Về Latency (`p50 = 190 ms`, `p99 = 1700 ms`):** Nút thắt không nằm ở CPU của container Agent mà nằm ở **thời gian phản hồi của Upstream LLM (`mock_llm.generate`)** vốn bị giới hạn cứng bởi độ trễ mạng/xử lý I/O (`~120–180 ms` cho request thường và `+1500 ms` cho 3% request chậm). Do ứng dụng là **I/O-bound (async)** chứ không phải CPU-bound, 1 instance Uvicorn async đã đủ sức chờ hàng chục request I/O song song; việc thêm 3 instance không thể làm 1 cuộc gọi LLM đơn lẻ chạy nhanh hơn.
   - **Về Throughput (`RPS ≈ 66 req/s` với 100 Locust users):** Trong `locustfile.py`, mỗi Locust user có thời gian nghỉ `wait_time = between(0.5, 2.0)` (trung bình nghỉ `1.25 giây` + `~0.21 giây` thời gian phản hồi = `~1.46 giây` cho mỗi chu kỳ). Theo định luật Little's Law, thông lượng tối đa mà 100 Locust users sinh ra là $\text{RPS} \approx \frac{100}{1.25 + 0.21} \approx 68\text{ req/s}$. Như vậy ở mức 100 users có `wait_time`, hệ thống bị giới hạn bởi **tốc độ phát sinh tải của client (client-side pacing)** và **độ trễ I/O của LLM upstream**. Để giảm `p50`/`p99` của LLM trong thực tế, cần dùng **Semantic Caching (Redis)**, **Prompt Compression**, **Streaming (SSE)** để giảm TTFT, hoặc chọn model nhỏ/nhanh hơn kèm cơ chế timeout + hedging request.

---

## 6. Kết luận

- **3 điều quan trọng nhất học được về Benchmark & Observability:**
  1. **Không bao giờ đánh giá hệ thống qua số trung bình (`average`):** Latency trung bình che giấu hoàn toàn trải nghiệm của nhóm người dùng gặp sự cố ở phần đuôi (`p95`, `p99`). Mọi SLO về độ trễ bắt buộc phải đặt trên phân vị (`p95`/`p99`) và kiểm chứng dưới tải thực tế bằng công cụ load test (`load_test.py`, Locust).
  2. **Chất lượng AI phải được đo lường tách biệt với sức khỏe hạ tầng:** Một hệ thống AI Agent có thể đạt 100% uptime, latency thấp, chi phí rẻ nhưng lại trả lời sai hoàn toàn (như khi tụt về `v1`). Cần kết hợp **Quality Gate (`run_eval.py` trên Golden Dataset)** trong CI/CD với chỉ số kinh tế **`Cost / câu trả lời đúng`** để đánh giá đúng giá trị của RAG.
  3. **Liên kết chặt chẽ 3 trụ cột Metrics – Traces – Logs qua `trace_id`:** Metrics (Prometheus/Grafana) giúp phát hiện *khi nào* hệ thống vi phạm SLO; Distributed Tracing (OpenTelemetry/Jaeger) chỉ ra chính xác *span nào* (`chat mock-llm-small` chiếm 98.75%) gây nghẽn; và Structured JSON Logs đính kèm `trace_id` cho phép truy xuất tức thì ngữ cảnh lỗi chi tiết của đúng request đó.
- **Nếu đưa agent này lên production thật, tôi sẽ bổ sung thêm các Metric & Alert sau:**
  - **Metrics:**
    - `llm_time_to_first_token_seconds` (Histogram): Đo độ trễ đến token đầu tiên (TTFT) khi dùng streaming.
    - `agent_retrieval_similarity_score` (Histogram) & `agent_cache_hit_total` (Counter): Theo dõi độ tương đồng vector của tài liệu RAG và tỉ lệ trúng bộ nhớ đệm Redis.
    - `agent_rate_limit_rejected_total` (`429`) & `agent_budget_rejected_total` (`402`) (Counter): Giám sát số lượng request bị từ chối bởi tầng bảo mật/ngân sách.
    - Metric ở tầng **Nginx / Ingress Load Balancer** (`nginx_http_request_duration_seconds`, mã `502`/`504`) để bắt các lỗi gateway timeout mà request chưa kịp vào tới process của Agent.
  - **Alerts:**
    - `RAGZeroHitRateAlert`: Báo động khi tỷ lệ `retrieval hit ratio < 20%` kéo dài 5 phút (bắt lỗi Vector DB rỗng hoặc tụt version như thí nghiệm E).
    - `Gateway5xxSpikeAlert`: Báo động từ phía Load Balancer/Synthetic Probe bên ngoài khi xuất hiện lỗi `502`/`504` (bắt trường hợp container bị treo/pause mà metric nội bộ của agent không ghi nhận được).
    - `LLMQualityScoreDropAlert`: Báo động khi điểm chấm tự động (Online LLM-as-a-Judge / User Thumbs-down rate) tụt xuống dưới ngưỡng cho phép.
