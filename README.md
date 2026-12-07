# Nearby Places LINE Bot

使用 **FastAPI** + **Google Places API (New)** 打造的 LINE Bot，當使用者分享目前位置後，自動篩選並以 **LINE Flex Message Carousel** 呈現附近高評價且營業中的地點。

## 功能特色

- **Google Places API (New)**：呼叫 `places.googleapis.com/v1/places:searchNearby` 搭配 `X-Goog-FieldMask` 精準取得所需欄位。
- **嚴格篩選條件**：
  - ⭐ 評分 `>= 4.0` 星
  - 💬 評論數 `>= 30` 則
  - 🟢 目前營業中（`currentOpeningHours.openNow == true`）
- **Haversine 距離計算**：以球面大圓公式精確計算使用者與各店家的直線距離（公尺 / 公里），並依距離由近到遠排序。
- **LINE Flex Message Carousel**：卡片式呈現「營業中」標籤、分類、距離、星等、評論數、價位、地址，以及 **Google Maps 導航**與**一鍵撥號**按鈕。
- **Quick Reply 分類切換**：支援快速切換 `🍽️ 餐廳`、`🍜 小吃`、`🏞️ 親子公園`、`🧭 觀光景點`、`🧋 冰品飲料`、`☕ 咖啡廳`、`🥐 甜點麵包`、`🍸 酒吧餐酒`，並附帶一鍵「📍 分享目前位置」與「➕ 我要更多推薦」。
- **圖片代理端點（選用）**：設定 `PUBLIC_BASE_URL` 後，透過 `/api/photo` 代理 Google Places 照片，避免在 Flex Message 中暴露 API Key。

## 專案結構

```text
nearby-places-linebot/
├── app/
│   ├── main.py                  # FastAPI Webhook、/health、/api/photo
│   ├── config.py                # Pydantic Settings 環境變數管理
│   ├── models.py                # Place 資料模型與分類關鍵字對應
│   ├── utils/
│   │   └── geo.py               # Haversine 距離公式與距離格式化
│   └── services/
│       ├── places.py            # Google Places API (New) 查詢、篩選與排序
│       └── flex_builder.py      # LINE Flex Carousel 與 Quick Reply 建構器
├── tests/                       # Pytest 單元測試與 Webhook 測試
├── Dockerfile
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## 快速開始

### 1. 安裝依賴

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 設定環境變數

複製 `.env.example` 為 `.env` 並填入你的金鑰：

```bash
cp .env.example .env
```

| 環境變數 | 必填 | 預設值 | 說明 |
| --- | :---: | --- | --- |
| `LINE_CHANNEL_ACCESS_TOKEN` | 是 | - | LINE Messaging API Channel Access Token |
| `LINE_CHANNEL_SECRET` | 是 | - | LINE Messaging API Channel Secret |
| `GOOGLE_PLACES_API_KEY` | 是 | - | 已啟用 Places API (New) 的 Google API Key |
| `SEARCH_RADIUS_METERS` | 否 | `1500` | 搜尋半徑（公尺） |
| `MIN_RATING` | 否 | `4.0` | 最低星等門檻 |
| `MIN_REVIEW_COUNT` | 否 | `30` | 最低評論數門檻 |
| `MAX_RESULTS` | 否 | `10` | Carousel 最多顯示筆數（上限 12） |
| `LANGUAGE_CODE` | 否 | `zh-TW` | Google Places 回傳語系 |
| `PUBLIC_BASE_URL` | 否 | `""` | 對外 HTTPS 網址（設定後自動啟用 `/api/photo` 卡片縮圖） |

### 3. 啟動服務

```bash
uvicorn app.main:app --reload --port 8000
```

在 LINE Developers Console 將 Webhook URL 設為：

```text
https://<your-domain>/webhook
```

並確認開啟 **Use webhook**。

### 4. 執行測試

```bash
pip install pytest pytest-asyncio
pytest
```

## Google Cloud Run (GCP) 部署

本專案已針對 **GCP Cloud Run** 最佳化（支援動態 `$PORT`、反向代理標頭、`.dockerignore`、`cloudbuild.yaml` 與一鍵部署腳本）。

### 方法一：GCP Console 直接連動 GitHub（最簡單，推薦）

1. 前往 [Google Cloud Console → Cloud Run](https://console.cloud.google.com/run)，點擊 **「建立服務 (Create Service)」**。
2. 選擇 **「從存放區持續部署 (Continuously deploy from a repository)」** → 點擊 **「設定 Cloud Build」** → 連結 GitHub 並選擇 `davinslin-0524/nearby-places-linebot`，分支選 `main`，建置類型選 **Dockerfile**。
3. 區域建議選擇 **`asia-east1`（台灣）**。
4. 驗證選擇 **「允許未經驗證的叫用 (Allow unauthenticated invocations)」**（LINE Webhook 必須能公開呼叫）。
5. 展開 **「容器、網路、安全性」→「變數與密鑰」**，新增以下環境變數：
   - `LINE_CHANNEL_ACCESS_TOKEN`
   - `LINE_CHANNEL_SECRET`
   - `GOOGLE_PLACES_API_KEY`
6. 點擊 **「建立」** 完成首次部署後，複製產生的服務網址（例如 `https://nearby-places-linebot-xxxx-de.a.run.app`）：
   - 回到 Cloud Run 編輯並部署新修訂版本，補上 `PUBLIC_BASE_URL=https://<你的-cloud-run-網址>`（啟用 Flex 卡片店家照片）。
   - 到 **LINE Developers Console → Messaging API** 將 Webhook URL 設為 `https://<你的-cloud-run-網址>/webhook`，並開啟 **Use webhook**。

### 方法二：GCP Cloud Shell 一鍵部署

直接在 GCP Console 右上角開啟 **Cloud Shell**，貼上以下指令：

```bash
git clone https://github.com/davinslin-0524/nearby-places-linebot.git
cd nearby-places-linebot
cp .env.example .env
# 編輯 .env 填入 LINE_CHANNEL_ACCESS_TOKEN、LINE_CHANNEL_SECRET、GOOGLE_PLACES_API_KEY
nano .env

chmod +x scripts/deploy-gcp.sh
./scripts/deploy-gcp.sh
```

腳本會自動啟用所需 GCP API、部署到 `asia-east1` Cloud Run、自動回填 `PUBLIC_BASE_URL`，並在最後印出可直接貼到 LINE Console 的 Webhook URL。

## Docker 本機測試

```bash
docker build -t nearby-places-linebot .
docker run -p 8000:8000 --env-file .env nearby-places-linebot
```
