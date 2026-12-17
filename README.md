# CRASH: Crash Risk Analysis of Spatiotemporal Hotspots
**Visual Diagnosis and Prioritization of Urban Traffic Accident Hotspots**

CSC9005 Data Visualization Final Project. 
本系統為純前端、可離線運作的視覺分析（Visual Analytics）網頁系統，使用 **D3.js (v5)** 建置，協助市府交通安全人員探索台北市道路交通事故的時空分布、診斷熱點成因，並排出改善優先順序。

---

## 系統視圖與互動功能 (V1–V4)

系統採 2×2 四宮格排版（左上 V1、右上 V2、左下 V3、右下 V4），四個視圖共用同一個狀態 `appState` 並互相連動：

* **V1 空間分布與熱點地圖（左上）：** 顯示事故點位與 DBSCAN 熱點半徑圈。支援滑鼠滾輪縮放與拖曳，點擊熱點圈可連動其他視圖。
* **V2 7×24 時段事故熱度矩陣（右上）：** 橫軸 0–23 小時、縱軸週一至週日。點擊格子可篩選特定時段；選定熱點時自動切換為 **Lift 差異模式**（紅＝高於全市平均、藍＝低於平均）。
* **V3 車種碰撞組合矩陣（左下）：** 呈現「A 車種 × B 車種」的事故件數或嚴重度。點擊格子可篩選特定碰撞組合；選定熱點時同樣切換為 **Lift 差異模式**。
* **V4 熱點排行與細節比較（右下）：** 列出各熱點的事故件數、A1 死亡／A2 受傷人數、平均嚴重度與加權優先分數。可透過上方滑桿動態調整「死亡權重」重新排序。

---

## 專案檔案結構

```text
CRASH-Traffic-Hotspots/
├── index.html          # 主系統網頁（含 V1–V4 四視圖與連動邏輯）
├── d3.v5.min.js        # D3.js v5 函式庫（離線運作必備）
├── accidents.json      # 前處理後的正式事故資料（尚未匯入時預設使用假資料）
└── README.md           # 專案說明文件