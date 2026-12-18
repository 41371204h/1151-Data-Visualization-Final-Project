# CRASH 前處理：完整資料說明

`preprocess/preprocess.py` 會產生兩組檔案：

| 檔案 | 內容 | 進 git |
|---|---|---|
| `accidents.json`（根目錄） | 網頁用：22,647 件事故，精簡欄位，車種已對應成 index.html 的 6 類 | ✓ |
| `hotspots.json`（根目錄） | 網頁用：預設參數（eps 50 m、minPts 15）的 185 個熱點 | ✓ |
| `taipei_districts.geojson`（根目錄） | 台北市 12 區邊界（WGS84） | ✓ |
| `preprocess/output/accidents.csv` | 完整欄位版（下方說明），車種保留 7 類＋無對象 | ✗ 可重新產生 |
| `preprocess/output/hotspots_all_params.json` | 30 組 DBSCAN 參數各自的熱點結果（做 T4 參數滑桿用） | ✗ 可重新產生 |

網頁用的兩個 JSON 欄位見根目錄 README；以下說明完整版。
來源：政府資料開放平臺 114 年度（2025）A1/A2 交通事故資料，只保留「臺北市政府警察局」處理的案件。

## 重新產生資料

1. 從政府資料開放平臺下載「114年度A1交通事故資料.csv」與「114年度A2交通事故資料_1.csv」～「_12.csv」，放進 `data/raw/`
2. 在專案根目錄執行：

```bash
pip install -r preprocess/requirements.txt
python -X utf8 preprocess/preprocess.py
```

約需 1–2 分鐘，會覆寫根目錄的三個網頁資料檔。

## accidents.csv 欄位

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | int | 事故編號，0 起算；`hotspots_all_params.json` 的 `members` 指向這個 |
| `date` | YYYY-MM-DD | 發生日期 |
| `month` | 1–12 | |
| `weekday` | 0–6 | **0 = 週一**，6 = 週日（V2 的列） |
| `hour` | 0–23 | V2 的欄 |
| `lat`, `lon` | float | WGS84 |
| `district` | 類別 | 行政區，例：大安區 |
| `cls` | A1 / A2 | A1 = 24 小時內死亡 |
| `deaths`, `injuries` | int | 死亡、受傷人數 |
| `sev` | int | 預設嚴重度 = 10×死亡 + 1×受傷（前端調權重時自己重算） |
| `v1`, `v2` | 類別 | 主要 / 次要當事者車種（已排除乘客）：機車、小客車、小貨車、大型車、自行車、行人、其他；`v2` 另有「無對象」（單車事故） |
| `combo` | 字串 | `v1×v2`，例：機車×小客車（有方向性，v1 是第一當事者） |
| `n_parties` | int | 當事者數（不含乘客） |
| `acc_type` / `acc_sub` | 類別 | 車與車／人與車／車輛本身；子類：側撞、追撞… |
| `cause_group` | 類別 | 肇因分組（10 類，見下） |
| `cause` | 字串 | 原始主要肇因（100 種，tooltip 用） |
| `road` / `road_sub` | 類別 | 交岔路／單路部分／圓環廣場；子類：四岔路、直路… |
| `signal` | 類別 | 號誌種類：行車管制號誌、無號誌、閃光號誌… |
| `speed_limit` | int | 速限 |
| `weather`, `light` | 類別 | 天候、光線（**光線見注意事項**） |
| `location` | 字串 | 發生地點（已去掉「臺北市」） |
| `stability` | 0–1 | 這件事故在 30 組參數中有幾 % 被歸入熱點（T4） |

肇因分組：跟車變換車道、路口未讓車、轉彎迴轉不當、分心未注意、不明、其他、違反號誌標線、未禮讓行人、超速酒駕、行人因素。

## hotspots_all_params.json 結構

```
meta: { eps_list:[30..80], minpts_list:[10..30], default_setting:"e50_m15",
        vehicle_order:[...], cause_order:[...], severity_default:{...} }
settings: {
  "e50_m15": { eps, minPts, clusters: [
     { id, name:"基隆路 × 羅斯福路", district, n, a1, deaths, injuries,
       lat, lon, radius_m, stability, members:[事故 id...], hull:[[lon,lat]...] }
  ]}, ...
}
```

- 參數 key 格式：`e{eps}_m{minPts}`，eps 為公尺。前端滑桿只能選 `eps_list` × `minpts_list` 的組合。
- `stability` = 熱點成員的平均穩定度；越接近 1 代表換參數也一直存在（T4）。
- `hull` 是凸包，點數不足或共線時為空陣列，改畫以 `radius_m` 為半徑的圓。

## 注意事項

1. **光線欄位不能直接用**：台北的資料沒有「日間自然光」類別，白天的事故大多記成「有照明未開啟或故障」或「無照明」。要分日夜請用 `hour`。
2. **A1 很少**：全年只有 57 件 A1（死亡 58 人）。預設參數下只有 13 件死亡事故落在熱點內，大部分熱點 `a1 = 0`。
3. 乘客在原始資料也是「當事者」，`v1`/`v2` 已排除乘客，否則會出現「機車×乘客」這種假組合。
4. eps 超過約 100 m 時 DBSCAN 會沿幹道串成上萬件的大群，所以網格上限設在 80 m。
