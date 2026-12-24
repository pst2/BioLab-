<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0ea5e9,100:6366f1&height=220&section=header&text=BioLab%20Workspace&fontSize=60&fontColor=ffffff&fontAlignY=38&desc=A%20Modern%20Full-Stack%20Bioinformatics%20%26%20Genomics%20Platform&descAlignY=58&descSize=18&descColor=cbd5e1" width="100%"/>

<br/>

<p>
  <a href="https://github.com/pst2/BioLab-/actions">
    <img src="https://img.shields.io/badge/Tests-95%2F95%20Passed-22c55e?style=for-the-badge&logo=pytest&logoColor=white" alt="Tests 95/95 Passed" />
  </a>
  <a href="https://www.python.org/downloads/">
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
  </a>
  <a href="https://fastapi.tiangolo.com/">
    <img src="https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI 0.115" />
  </a>
  <a href="https://nextjs.org/">
    <img src="https://img.shields.io/badge/Next.js-15.5.18-000000?style=for-the-badge&logo=nextdotjs&logoColor=white" alt="Next.js 15.5.18" />
  </a>
  <a href="https://react.dev/">
    <img src="https://img.shields.io/badge/React-19-61dafb?style=for-the-badge&logo=react&logoColor=black" alt="React 19" />
  </a>
  <a href="https://www.typescriptlang.org/">
    <img src="https://img.shields.io/badge/TypeScript-5-3178c6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript 5" />
  </a>
</p>

<br/>

> **🧬 Multi-Provider Gene Discovery (NCBI · Ensembl · UniProt · BV-BRC) · 🗺️ Interactive IGV.js 3.8 Genome Browser · 🔬 Multi-FASTA, IUPAC & Protein Analysis · ⚡ 6-Frame ORF & Async BLAST · 📑 7 Research-Grade Export Formats · 💾 Local-First & FAIR Provenance**

<br/>

<a href="#-giới-thiệu-tổng-quan--overview">Tổng quan / Overview</a> •
<a href="#-tính-năng-nổi-bật--key-features">Tính năng / Features</a> •
<a href="#-kiến-trúc-hệ-thống--architecture">Kiến trúc / Architecture</a> •
<a href="#-kết-quả-thực-nghiệm--hiệu-năng--benchmarks">Thực nghiệm / Benchmarks</a> •
<a href="#-hướng-dẫn-cài-đặt--chạy--quick-start">Cài đặt / Quick Start</a> •
<a href="#-kiểm-thử-tự-động--testing-suite">Kiểm thử / Tests</a> •
<a href="#-chuẩn-dữ-liệu-fair--xuất-file-nghiên-cứu">Xuất dữ liệu / Exports</a> •
<a href="#-công-bố-khoa-học--academic-publication">Công bố / Publication</a>

<br/>

</div>

---

## 🌟 Giới thiệu tổng quan / Overview

**BioLab Workspace** là nền tảng web tin sinh học tích hợp (**Full-Stack Bioinformatics & Genomics Platform**) phục vụ tra cứu, phân tích và trực quan hóa dữ liệu di truyền trên một không gian làm việc thống nhất (**Bento Grid Workspace**), được thiết kế theo triết lý **Local-First & Multi-Provider Fault Tolerance**.

### 📌 Tiến độ hiện tại của dự án (Current Release Highlights)
- **Điều phối đa nguồn dung lỗi (Multi-Provider Orchestration)**: Tích hợp vận hành trực tuyến **4 cơ sở dữ liệu quốc tế** gồm **NCBI Entrez**, **Ensembl REST**, **UniProtKB**, **BV-BRC** (cùng adapter mở rộng dự phòng cho **Phytozome**), hỗ trợ tra cứu rõ ràng từng nguồn (`provider`) hoặc tự động chuyển đổi dự phòng (`fallback`) trong `~1.5s`, giải quyết chính xác tọa độ locus hệ gen nhân sơ/WGS và định danh tính năng PATRIC (`fig|...`) / RefSeq.
- **Quản trị nguồn gốc dữ liệu định hướng FAIR**: Tự động trích xuất, chuẩn hóa và hiển thị đồng bộ `taxid`, `genome_assembly`, `accession_version`, `source` cùng các cờ minh bạch (`fallback_used`, `is_synthetic`) xuyên suốt Backend SQLite và giao diện chi tiết Gen.
- **Trực quan hóa hệ gen tương tác với IGV.js 3.8.5**: Tích hợp bộ **Dynamic FASTA Slicing** cắt lát trình tự 1-based inclusive theo cửa sổ tọa độ kèm vùng đệm (`LOCUS_PADDING = 5,000 bp`), tự động chuẩn hóa tọa độ mạch âm (`strand = -1`) và truyền tải an toàn qua tầng **Next.js Server Proxy** (`/api/backend`).
- **Bộ thuật toán phân tích trình tự & lý hóa Protein đã kiểm chứng**:
  - Tự cài đặt bằng Python thuần: phân tách **Multi-FASTA**, tự động phân loại **DNA/RNA/Protein**, ánh xạ bổ sung đảo ngược **15 mã suy biến IUPAC** độ phức tạp tuyến tính `O(n)`, cửa sổ trượt thích ứng **GC / GC-skew**, và quét khung đọc mở **6-Frame ORF** (`ATG`, `GTG`, `TTG`, `CTG`) chuẩn hóa tọa độ mạch âm về hệ quy chiếu mạch thuận.
  - Tích hợp có kiểm soát biên nhân `Bio.SeqUtils.ProtParam` (**Biopython v1.88**) để tính 4 chỉ số lý hóa protein (**MW**, **pI** trên miền `pH ∈ [0, 14]`, **GRAVY**, **Extinction Coefficient** ở trạng thái khử/oxy hóa) và thống kê nhóm axit amin — trùng khớp `100%` với Biopython và thống nhất cao với máy chủ tham chiếu quốc tế **ExPASy ProtParam** (sai lệch MW `< 0.0015%`).
- **Căn hàng tương đồng BLAST bất đồng bộ & Khai phá y văn PubMed**: Điều phối tác vụ BLAST không chặn kết nối **EMBL-EBI / UniProt BLAST API** (kèm trình xem căn hàng 3 dòng trực quan), kết hợp tra cứu bài báo **PubMed** và xuất **7 định dạng nghiên cứu chuẩn** (`FASTA`, `GenBank`, `BED`, `JSON`, `CSV UTF-8 BOM`, `BibTeX`, `RIS`).
- **Kiểm soát chất lượng & Sẵn sàng triển khai Cloud**: Vượt qua **95/95 bài kiểm thử tự động (`100%`)** trên 11 tệp kiểm thử (độ bao phủ câu lệnh Backend đạt `62.2%`), đóng gói sẵn **Docker Compose**, cấu hình triển khai **Render (`render.yaml`) + Vercel** và workflow GitHub Actions tự động giữ kết nối máy chủ (`keep_alive.yml`).

```text
                  ┌─────────────────────────────────────────────────────────┐
                  │                 QUY TRÌNH TRUY VẤN DỮ LIỆU              │
                  │ In-Memory Cache ──► Local SQLite ──► NCBI Entrez API    │
                  │ ──► Multi-Provider Fallback (Ensembl / UniProt / BV-BRC)│
                  │ ──► FAIR Provenance Tracking & 7-Format Research Export │
                  └─────────────────────────────────────────────────────────┘
```

---

## ✨ Tính năng nổi bật / Key Features

<table>
<tr>
<td width="50%" valign="top">

### 🧬 1. Khám phá Gen Đa Nhà Cung Cấp
- **4 Nguồn vận hành thực tế + 1 Adapter mở rộng**: NCBI Entrez, Ensembl, UniProtKB, BV-BRC (+ Phytozome adapter).
- **Tham số truy vấn linh hoạt**: Hỗ trợ chỉ định `provider` (`ncbi`, `ensembl`, `uniprot`, `bvbrc`, `phytozome`, `all`, `auto`), chế độ `mode` và cờ `fallback=true/false`.
- **Hỗ trợ cả Sinh vật nhân thực & Nhân sơ**: Xử lý đầy đủ tọa độ nhiễm sắc thể chuẩn lẫn bản ghi WGS contig / PATRIC / RefSeq ở vi khuẩn và virus.
- **Siêu dữ liệu nguồn gốc FAIR**: Lưu trữ và hiển thị `genome_assembly`, `taxid`, `accession_version`, `source`.

### 🗺️ 2. Trình duyệt Hệ gen IGV.js Tích hợp
- **Trực quan hóa Locus trên trình duyệt**: Phóng đại mượt mà từ quy mô nhiễm sắc thể xuống từng nucleotide (`bp`) ngay trong giao diện Bento Grid.
- **Dynamic FASTA Slicing**: Cắt lát trình tự động theo vùng tọa độ yêu cầu kèm vùng đệm ngữ cảnh, tối ưu băng thông cho các gen kích thước lớn.
- **Bảo mật qua Next.js Server Proxy**: Các yêu cầu tải track từ trình duyệt đi qua `/api/backend` giúp ẩn hoàn toàn `X-API-Key` phía máy chủ.

</td>
<td width="50%" valign="top">

### 🔬 3. Phân tích Trình tự, ORF & BLAST
- **Multi-FASTA & 15 Mã IUPAC**: Xử lý đồng thời nhiều bản ghi FASTA, hỗ trợ ký tự khuyết (`-`), Uracil (`U`) và toàn bộ bảng mã suy biến IUPAC (`R, Y, S, W, K, M, B, D, H, V, N`).
- **6-Frame ORF Finder**: Quét đồng thời 6 khung đọc (`+1, +2, +3, -1, -2, -3`), hỗ trợ codon mở đầu thay thế và ánh xạ chính xác tọa độ mạch âm về chuỗi gốc.
- **Protein Physicochemical Profiler**: Tính toán MW (Da), pI, GRAVY, hệ số hấp thụ quang (khử / disulfide) và biểu đồ phân nhóm tính chất axit amin.
- **Async BLAST Runner**: Gửi job BLAST bất đồng bộ tới EMBL-EBI / UniProt, tối ưu thời gian thăm dò (polling) và gắn nhãn tường minh `is_synthetic` nếu rơi vào chế độ mô phỏng ngoại tuyến.

### 📑 4. Xuất Dữ liệu Nghiên cứu & Giao diện Hiện đại
- **7 Định dạng học thuật chuẩn**: `FASTA`, `GenBank (.gb)`, `BED`, `JSON`, `CSV` (chuẩn RFC 5987/8187 + UTF-8 BOM hiển thị chuẩn tiếng Việt trên Excel), `BibTeX` (tự động escape ký tự LaTeX) và `RIS`.
- **Thiết kế Bento Grid hiện đại**: Hỗ trợ song ngữ **Tiếng Việt 🇻🇳 / Tiếng Anh 🇬🇧** và chuyển đổi giao diện **Sáng / Tối (Light / Dark Mode)**.

</td>
</tr>
</table>

---

## 🏛 Kiến trúc Hệ thống / Architecture

```text
                          ╔═══════════════════════════════════════╗
                          ║       Next.js 15.5.18 Frontend        ║
                          ║  (React 19 · TypeScript 5 · IGV 3.8)  ║
                          ╚═══════════════════╤═══════════════════╝
                                              │ Server Proxy /api/backend
                                              │ (Injects X-API-Key server-side)
                                              ▼
                          ╔═══════════════════════════════════════╗
                          ║         FastAPI 0.115 Backend         ║
                          ║  API Key · SlowAPI · CORS · Metrics   ║
                          ╚═══════════════════╤═══════════════════╝
                                              │
         ┌────────────────────┬───────────────┴───────────────┬───────────────────┐
         ▼                    ▼                               ▼                   ▼
  ┌─────────────┐     ┌───────────────┐               ┌────────────────┐   ┌──────────────┐
  │ In-Memory   │     │ SQLite 7-Table│               │ Bioinformatics │   │ 7-Format     │
  │ RAM Cache   │     │ ORM (Alembic) │               │ Sequence Core  │   │ Export Suite │
  └──────┬──────┘     └───────┬───────┘               └────────────────┘   └──────────────┘
         │                    │ (FAIR Provenance:
         ▼                    │  taxid, assembly, accession_version)
  ╔═══════════════════════════╧═══════════════════════════════════╗
  ║               Multi-Provider Orchestrator                     ║
  ╚═══════════════════════════╤═══════════════════════════════════╝
                              │
      ┌───────────┬───────────┼───────────┬───────────────┐
      ▼           ▼           ▼           ▼               ▼
    NCBI       Ensembl     UniProt     BV-BRC         Phytozome
  (Entrez)     (REST)      (REST)   (PATRIC/API)   (Plant Adapter)
```

### 3 Chế độ truy xuất dữ liệu (Retrieval Modes)
| Chế độ | Cơ chế hoạt động | Ứng dụng thực tế |
| :--- | :--- | :--- |
| `local_first` *(Mặc định)* | Kiểm tra RAM Cache $\rightarrow$ SQLite nội bộ trước; nếu chưa có mới gọi API quốc tế và tự động lưu chuẩn hóa | Phản hồi tức thì (`0.68 – 2.35 ms`), giảm tải và tránh chạm ngưỡng Rate Limit quốc tế |
| `local_only` *(Ngoại tuyến)* | Chỉ truy xuất trên dữ liệu đã lưu trong cơ sở dữ liệu nội bộ, không phát sinh kết nối ra Internet | Đảm bảo tính tái lập dữ liệu nghiên cứu, làm việc ổn định khi mất kết nối mạng |
| `external_refresh` *(Làm mới)* | Chủ động truy vấn lại dữ liệu mới nhất từ nhà cung cấp quốc tế và cập nhật đè bản ghi cục bộ | Đồng bộ phiên bản chú giải hệ gen và trình tự mới nhất từ NCBI / Ensembl / UniProt |

### Lược đồ 7 Bảng Cơ sở dữ liệu Nội bộ (SQLite + SQLAlchemy ORM)
- `genes` (`GeneRecord`): Thực thể trung tâm lưu hồ sơ gen, tọa độ nhiễm sắc thể và siêu dữ liệu FAIR (`taxid`, `genome_assembly`, `accession_version`, `source`).
- `sequences` (`SequenceRecord`): Lưu trữ trình tự nucleotide/protein nguyên bản và các chỉ số phân tích (`sequence_length`, `gc_content_percent`).
- `cache_entries` (`CacheEntry`): Lưu đệm JSON payload đa nguồn và kết quả tác vụ BLAST theo thời gian sống (`TTL 120s – 7,200s`).
- `search_history` (`SearchHistory`): Ghi nhận lịch sử từ khóa, chế độ truy xuất và nguồn dữ liệu phục vụ thống kê mức độ tự chủ dữ liệu cục bộ.
- `request_metrics` (`RequestMetric`): Thu thập tự động thời gian xử lý (`time.perf_counter()`) và mã trạng thái HTTP từ `RequestMetricsMiddleware`.
- `research_papers` (`ResearchPaper`): Lưu trữ siêu dữ liệu bài báo khoa học PubMed (`pubmed_id`, `doi`, `title`, `authors`, `journal`, `year`).
- `system_logs` (`SystemLog`): Lược đồ quản trị nhật ký sự kiện tập trung, quản lý phiên bản qua Alembic Migration.

---

## 📊 Kết quả Thực nghiệm & Hiệu năng / Benchmarks

### 1. Hiệu năng thời gian phản hồi (`n = 30` lần đo lặp độc lập mỗi kịch bản)
*Môi trường đo kiểm: AMD Ryzen 5 7235HS, 20 GB DDR5 RAM, Windows 11 64-bit, Python 3.10.8, FastAPI 0.115.0, SQLite 3.39.4.*

| Phương thức truy xuất | Thời gian phản hồi (Trung bình ± SD) | Khoảng biến thiên (Min – Max) | Hệ số tăng tốc so với NCBI |
| :--- | :---: | :---: | :---: |
| **Bộ nhớ đệm RAM (In-Memory Cache)** | **0.68 ± 0.14 ms** | `0.46 – 0.95 ms` | **~4,430×** |
| **Cơ sở dữ liệu nội bộ (Local SQLite)** | **2.35 ± 0.58 ms** | `1.20 – 3.50 ms` | **~1,282×** |
| **Endpoint thống kê (`/api/v1/system/stats`)** | **403.92 ± 74.26 ms** | `113.52 – 490.93 ms` | *Khác tác vụ (`< 500 ms` SLA)* |
| **Truy vấn mạng NCBI Entrez trực tiếp** | **3,012.45 ± 268.40 ms** | `2,500 – 3,500 ms` | `1.00×` *(Cơ sở)* |

### 2. Độ ổn định vận hành & Kiểm soát bảo mật
- **821 yêu cầu HTTP thực nghiệm** ghi nhận qua `request_metrics`: đạt tỷ lệ thành công **100% (`771/771` mã `200 OK`)** trên toàn bộ nhóm yêu cầu nghiệp vụ hợp lệ, đồng thời bắt giữ và phản hồi chính xác **100% (`50/50`)** các kịch bản kiểm thử bảo mật & dung lỗi chủ động (`401`, `404`, `405`, `429`, `500` ẩn traceback, `502`, `503`).
- **Bảo vệ chống vượt rào Rate Limit**: Mọi khóa `X-API-Key` không hợp lệ đều bị hạ cấp bắt buộc về địa chỉ IP thực của client, ngăn chặn tấn công sinh khóa giả để né giới hạn tần suất SlowAPI.

---

## 📂 Cấu trúc Thư mục / Project Structure

```text
BioLab-/
├── backend_scaffold/            # FastAPI 0.115 Backend (Python 3.10+)
│   ├── alembic/                 # Quản lý phiên bản lược đồ CSDL (Alembic Migrations)
│   ├── app/
│   │   ├── api/                 # Hệ thống RESTful Routers (/api/v1/*)
│   │   ├── bioinformatics/      # Multi-FASTA, IUPAC, 6-Frame ORF, Protein Analysis
│   │   ├── core/                # Cấu hình, Xác thực API Key, Rate Limit, Exceptions
│   │   ├── db/                  # SQLAlchemy 7-Table ORM Models & Session
│   │   ├── providers/           # Bộ điều phối đa nguồn (NCBI, Ensembl, UniProt, BV-BRC, Phytozome)
│   │   └── services/            # Cache 2 tầng, BLAST Runner, Dynamic FASTA Slicing, Export Suite
│   ├── tests/                   # 95 bài kiểm thử tự động (11 tệp kiểm thử pytest)
│   └── Dockerfile               # Container hóa dịch vụ Backend
├── bio_frontend/                # Next.js 15.5.18 Frontend (React 19, TypeScript 5, Tailwind CSS)
│   ├── app/api/backend/         # Next.js Server-Side Security Proxy
│   ├── components/              # Bento Grid Workspace, IGV.js 3.8 Viewer, BLAST & Protein Views
│   └── Dockerfile               # Container hóa giao diện Frontend
├── .github/workflows/           # GitHub Actions (keep_alive.yml tự động giữ kết nối Cloud)
├── docker-compose.yml           # Khởi chạy đồng bộ toàn hệ thống bằng 1 lệnh
└── render.yaml                  # Cấu hình triển khai Cloud tự động trên Render
```

---

## 🚀 Hướng dẫn Cài đặt & Chạy / Quick Start

### 🐳 Cách 1: Chạy bằng Docker Compose (Khuyên dùng - 1 lệnh duy nhất)

```bash
# 1. Clone mã nguồn
git clone https://github.com/pst2/BioLab-.git
cd BioLab-

# 2. Khởi chạy đồng bộ Backend + Frontend
docker compose up --build
```

- **Giao diện người dùng (Frontend)**: [http://localhost:3000](http://localhost:3000)
- **Tài liệu Swagger API (Backend)**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

### 🛠 Cách 2: Chạy trực tiếp trên máy trạm (Local Development)

#### Bước 1: Khởi động Backend (FastAPI)
```powershell
cd backend_scaffold

# Tạo và kích hoạt môi trường ảo
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows PowerShell (hoặc: source .venv/bin/activate trên Linux/macOS)

# Cài đặt thư viện phụ thuộc và nâng cấp lược đồ CSDL
pip install -r requirements.txt
alembic upgrade head

# Khởi động máy chủ FastAPI tại cổng 8000
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### Bước 2: Khởi động Frontend (Next.js 15.5)
```powershell
cd bio_frontend

# Cài đặt gói phụ thuộc Node.js và chạy môi trường phát triển
npm install
npm run dev
```

Truy cập không gian làm việc tại: **[http://localhost:3000](http://localhost:3000)**.

---

### ☁️ Cách 3: Triển khai Cloud (Render + Vercel)
- **Backend (`render.yaml`)**: Tích hợp sẵn Blueprint triển khai dịch vụ `biolab-backend` trên Render với cấu hình biến môi trường `API_KEYS`, `RATE_LIMIT_ENABLED`, `DATABASE_URL` và kịch bản `build.sh`.
- **Frontend (Vercel / Node Server)**: Cấu hình biến môi trường `BACKEND_URL` và `BACKEND_API_KEY` trỏ về Backend để tầng Server Proxy `/api/backend` tự động ủy quyền xác thực an toàn.

---

## 🧪 Kiểm thử Tự động / Testing Suite

Hệ thống được bảo vệ bởi **95 bài kiểm thử tự động (`95/95 Passed - 100%`)** trên 11 tệp kiểm thử độc lập (mở rộng từ mốc 83 bài kiểm thử nền tảng ban đầu với các bài kiểm thử tăng cường cho WGS/prokaryotic loci, BV-BRC PATRIC/RefSeq, trích xuất siêu dữ liệu FAIR `genome_assembly` / `accession_version` và chuyển đổi dự phòng đa nguồn):

```bash
cd backend_scaffold
pytest -v
```

```text
============================= test session starts =============================
platform win32 -- Python 3.10.8, pytest-8.3.3
plugins: anyio-4.12.1, asyncio-0.24.0
collected 95 items

tests/test_bioinformatics_upgrade.py ..............                      [ 14%]
tests/test_exceptions.py ....                                            [ 18%]
tests/test_health.py ....                                                [ 23%]
tests/test_ncbi_client.py ........                                       [ 31%]
tests/test_rate_limit.py ...                                             [ 34%]
tests/test_research_features.py .........................                [ 61%]
tests/test_search_services.py .......                                    [ 68%]
tests/test_security.py ......                                            [ 74%]
tests/test_sequence.py ..........                                        [ 85%]
tests/test_system.py ....                                                [ 89%]
tests/test_validators.py ..........                                      [100%]

============================= 95 passed in 18.63s =============================
```

---

## 📑 Chuẩn dữ liệu FAIR & Xuất file Nghiên cứu

Hệ thống hỗ trợ xuất đồng bộ **7 định dạng chuẩn** phục vụ trực tiếp quy trình phân tích nối tiếp và công bố khoa học:

| Định dạng | Endpoint API | Mục đích sử dụng trong nghiên cứu |
| :--- | :--- | :--- |
| **FASTA** | `GET /api/v1/export/gene/{id}/fasta` | Đưa vào căn hàng đa chuỗi (BLAST, Clustal Omega, MAFFT), dựng cây phát sinh |
| **GenBank** | `GET /api/v1/export/gene/{id}/genbank` | Bản ghi flatfile đầy đủ trường `LOCUS`, `DEFINITION`, `ACCESSION`, `FEATURES`, `ORIGIN` |
| **BED Track** | `GET /api/v1/export/gene/{id}/bed` | Nạp trực tiếp tọa độ vùng gen vào IGV Desktop, IGV.js hoặc UCSC Genome Browser |
| **JSON** | `GET /api/v1/export/gene/{id}/json` | Hồ sơ dữ liệu có cấu trúc kèm đầy đủ siêu dữ liệu nguồn gốc FAIR cho pipeline tự động |
| **CSV (UTF-8 BOM)** | `GET /api/v1/export/search/csv?q=...` | Bảng tổng hợp kết quả tra cứu đa nguồn chuẩn RFC 5987/8187, mở trực tiếp trên Excel không lỗi dấu |
| **BibTeX** | `GET /api/v1/export/citation/bibtex?pmid=...` | Tệp trích dẫn `.bib` tự động escape ký tự đặc biệt LaTeX, biên dịch an toàn trên Overleaf |
| **RIS** | `GET /api/v1/export/citation/ris?pmid=...` | Tệp trích dẫn `.ris` tương thích Zotero, Mendeley và EndNote |

---

## 📖 API Documentation

Khi Backend đang hoạt động, truy cập tài liệu đặc tả OpenAPI 3.1 trực quan tại:
- **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

### Danh mục các Endpoint API tiêu biểu
```text
GET  /api/v1/health                                 # Kiểm tra trạng thái vận hành hệ thống, SQLite và NCBI
GET  /api/v1/system/stats                           # Thống kê số lượng bản ghi nội bộ, trạng thái providers & tỷ lệ HTTP
GET  /api/v1/workspace/overview                     # Đánh giá tỷ lệ tự chủ dữ liệu cục bộ (Local-First Independence)
GET  /api/v1/genes/search?q=BRCA1&provider=all      # Tìm kiếm gen đa nguồn kèm chế độ truy xuất & fallback tự động
GET  /api/v1/genes/{id}                             # Truy xuất hồ sơ chi tiết gen, tọa độ nhiễm sắc thể & siêu dữ liệu FAIR
GET  /api/v1/sequence/igv/fasta?accession=...       # Cắt lát trình tự FASTA động (1-based inclusive) cho IGV.js
POST /api/v1/sequence/analyze                       # Phân tích Multi-FASTA, DNA/RNA/Protein, IUPAC, 6-Frame ORF, MW/pI/GRAVY
POST /api/v1/sequence/blast                         # Khởi tạo tác vụ căn hàng tương đồng BLAST bất đồng bộ (EBI / UniProt)
GET  /api/v1/sequence/blast/{job_id}                # Thăm dò trạng thái và nhận kết quả căn hàng chi tiết của tác vụ BLAST
GET  /api/v1/pubmed/search?q=BRCA1                  # Tra cứu bài báo khoa học liên quan từ cơ sở dữ liệu y văn PubMed
```

---

## 📚 Công bố Khoa học / Academic Publication

Các kết quả nghiên cứu về thiết kế kiến trúc và phát triển nền tảng **BioLab Workspace** đã được phản biện độc lập và công bố chính thức tại hội nghị khoa học quốc gia:

> **Phan Sơn Thịnh, Đồng Huy Giới, La Việt Hồng, Chu Đức Hà (2026)**, *"Xây dựng nền tảng web BioLab hỗ trợ tra cứu, phân tích và trực quan hóa dữ liệu di truyền"*, Kỷ yếu Hội nghị Khoa học Toàn quốc lần thứ VII về Nghiên cứu và Giảng dạy Sinh học ở Việt Nam, Trường Đại học Sư phạm – Đại học Thái Nguyên, tháng 08/2026, Nhà xuất bản Khoa học Tự nhiên và Công nghệ, **DOI: `10.15625/vap.2026.0150`**.

---

## 📄 Bản quyền / License

Dự án được phân phối dưới giấy phép **MIT License**.
Mọi ý kiến đóng góp, báo lỗi hoặc đề xuất mở rộng xin vui lòng tạo Issue hoặc Pull Request tại kho mã nguồn [GitHub BioLab](https://github.com/pst2/BioLab-).
