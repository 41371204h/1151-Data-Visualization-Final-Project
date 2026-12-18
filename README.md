# CRASH: Crash Risk Analysis of Spatiotemporal Hotspots
**Visual Diagnosis and Prioritization of Urban Traffic Accident Hotspots**

Data Visualization Final Project. 
本系統為純前端、可離線運作的視覺分析（Visual Analytics）網頁系統，使用 **D3.js (v5)** 建置，協助市府交通安全人員探索台北市道路交通事故的時空分布、診斷熱點成因，並排出改善優先順序。

---

## 系統視圖與互動功能 (V1–V4)

系統採 2×2 四宮格排版（左上 V1、右上 V2、左下 V3、右下 V4），四個視圖共用同一個狀態 `appState` 並互相連動：

* **V1 空間分布與熱點地圖（左上）：** 顯示事故點位與 DBSCAN 熱點半徑圈。支援滑鼠滾輪縮放與拖曳，點擊熱點圈可連動其他視圖。
* **V2 7×24 時段事故熱度矩陣（右上）：** 橫軸 0–23 小時、縱軸週一至週日。點擊格子可篩選特定時段；選定熱點時自動切換為 **Lift 差異模式**（紅＝高於全市平均、藍＝低於平均）。
* **V3 車種碰撞組合矩陣（左下）：** 呈現「A 車種 × B 車種」的事故件數或嚴重度。點擊格子可篩選特定碰撞組合；選定熱點時同樣切換為 **Lift 差異模式**。
* **V4 熱點排行與細節比較（右下）：** 列出各熱點的事故件數、A1 死亡／A2 受傷人數、平均嚴重度與加權優先分數。可透過上方滑桿動態調整「死亡權重」重新排序。

---

## 如何執行

瀏覽器直接雙擊 `index.html`（`file://`）會擋掉 `d3.json` 讀檔，請在專案資料夾開一個本機伺服器（不需要網路）：

```bash
python -m http.server 8000
```

再用瀏覽器開 <http://localhost:8000>。

---

## 專案檔案結構

```text
CRASH-Traffic-Hotspots/
├── index.html                # 主系統網頁（含 V1–V4 四視圖與連動邏輯）
├── d3.v5.min.js              # D3.js v5 函式庫（離線運作必備）
├── accidents.json            # 台北市 2025 年 22,647 件 A1/A2 事故（一筆一事故）
├── hotspots.json             # DBSCAN 熱點清單（預設 eps=50m, minPts=15，共 185 個，依件數排序）
├── hotspots_params.json      # 30 組 DBSCAN 參數各自的熱點（含成員事故 id），網頁實際載入這個
├── taipei_districts.geojson  # 台北市 12 區邊界（V1 底圖）
├── README.md                 # 專案說明文件
├── data/
│   ├── geo/towns-10t.json    # 全台鄉鎮界 TopoJSON（taiwan-atlas@2021.9.20）
│   └── raw/                  # 原始事故 CSV（約 600MB，不進 git，需自行下載）
└── preprocess/
    ├── preprocess.py         # Python 前處理：上面三個資料檔都由它產生
    ├── requirements.txt
    ├── DATA_DICTIONARY.md    # 完整欄位說明、前處理注意事項
    └── output/               # 完整中間檔（不進 git）
```

## 重新產生資料

把政府資料開放平臺下載的「114年度A1交通事故資料.csv」與「114年度A2交通事故資料_1～12.csv」放進 `data/raw/`，在專案根目錄執行：

```bash
pip install -r preprocess/requirements.txt
python -X utf8 preprocess/preprocess.py
```

前處理做了什麼：篩出臺北市 → 依「當事者順位」把一位當事者一列合併成一事故一列 → 排除乘客後取主要／次要當事者車種 → 衍生星期、小時、嚴重度、肇因分組 → 30 組參數的 DBSCAN 熱點與穩定度 → 行政區邊界轉 GeoJSON。細節見 [preprocess/DATA_DICTIONARY.md](preprocess/DATA_DICTIONARY.md)。

## 資料格式

資料來源：政府資料開放平臺「114 年度 A1/A2 交通事故資料」，只保留臺北市政府警察局處理的案件，由 Python 離線前處理產生。

`accidents.json` 每筆：

| 欄位 | 說明 |
|---|---|
| `id` | 事故編號（整數） |
| `lon`, `lat` | 經緯度 |
| `day` | 星期，0 = 週一 … 6 = 週日 |
| `hour` | 0–23 |
| `v1`, `v2` | 主要／次要當事者車種（已排除乘客）：機車、小客車、大貨車/公車、行人、腳踏車、其他。小貨車與單車事故（無碰撞對象）歸在「其他」 |
| `deaths`, `injuries` | 死亡、受傷人數 |
| `hotspot_id` | 所屬熱點（`"H1"`…），不在熱點內為 `null` |
| `cls` | `A1` / `A2` |
| `district` | 行政區 |
| `cause_group` | 肇因分組（10 類，例：路口未讓車、轉彎迴轉不當） |
| `road` | 道路型態：交岔路／單路部分／圓環廣場 |

`hotspots.json` 每筆：`id, name, district, lon, lat, radius`（經度單位）、`radius_m`（公尺）、`n`（件數）、`a1, deaths, injuries`、`stability`（在 30 組 DBSCAN 參數中被歸為熱點的平均比例，越接近 1 越穩定）。

`hotspots_params.json`：`{ eps_list, minpts_list, default, settings }`，`settings["e50_m15"]` 是該組參數的熱點陣列，欄位同 `hotspots.json` 再加上 `members`（成員事故 id）。網頁的 DBSCAN 滑桿切換的就是這 30 組；選定熱點後換參數，會用原熱點的成員找出重疊最多的新熱點（T4）。
