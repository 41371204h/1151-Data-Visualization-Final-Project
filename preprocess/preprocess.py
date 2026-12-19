"""
CRASH 前處理：政府開放資料「114年度 A1/A2 交通事故資料」→ 網頁可直接讀取的精簡檔案

用法（在專案根目錄執行）：
    pip install -r preprocess/requirements.txt
    python -X utf8 preprocess/preprocess.py                 # 原始 CSV 放在 data/raw/
    python -X utf8 preprocess/preprocess.py --raw 其他資料夾  # 或指定原始 CSV 所在資料夾

輸入：
    {raw}/114年度A1交通事故資料.csv、{raw}/114年度A2交通事故資料_*.csv（約 600MB，不進 git）
    data/geo/towns-10t.json（taiwan-atlas@2021.9.20 的鄉鎮界 TopoJSON）
輸出：
    網頁直接讀的（專案根目錄）：accidents.json、hotspots.json、hotspots_params.json、taipei_districts.geojson
    完整中間檔（preprocess/output/，不進 git）：accidents.csv、hotspots_all_params.json
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import ConvexHull
from sklearn.cluster import DBSCAN

ROOT = Path(__file__).resolve().parent.parent   # 專案根目錄
RAW = ROOT / "data" / "raw"                     # 可用 --raw 覆寫
GEO = ROOT / "data" / "geo" / "towns-10t.json"
OUT = ROOT / "preprocess" / "output"            # 完整中間檔
WEB = ROOT                                      # index.html 讀的檔案

POLICE = "臺北市政府警察局"          # 只保留台北市
CITY_GEO = "台北市"                  # taiwan-atlas 用的寫法
DEATH_W, INJ_W = 3, 1                # 預設嚴重度權重（前端可再調）

# DBSCAN 參數網格：前端滑桿只能選這些值（T4 穩定度也是用這組算）
EPS_LIST = [30, 40, 50, 60, 70, 80]  # 公尺
MINPTS_LIST = [10, 15, 20, 25, 30]   # 件

# ---------------------------------------------------------------- 類別對照
VEHICLE_MAP = {  # 大類別 → 6 類 + 其他
    "機車": "機車",
    "小客車(含客、貨兩用)": "小客車",
    "小貨車": "小貨車",
    "大客車": "大型車", "大貨車": "大型車", "半聯結車": "大型車",
    "全聯結車": "大型車", "曳引車": "大型車",
    "慢車": "自行車",
    "人": "行人",
}

# 依序比對，第一個命中的就是該群；沒命中歸「其他」
CAUSE_RULES = [
    ("不明", r"尚未發現|跡證不足|逃逸未查獲"),
    ("行人因素", r"穿越道路|橫越道路|地下道|嬉戲"),
    ("未禮讓行人", r"讓行人"),
    ("路口未讓車", r"未讓|讓車"),
    ("違反號誌標線", r"闖紅燈|違反|逆向|未依規定使用燈光"),
    ("轉彎迴轉不當", r"轉彎|迴轉|迴車"),
    ("跟車變換車道", r"距離|間隔|變換車道|超車|爭\(搶\)道|方向不定|靠右"),
    ("分心未注意", r"分心|未注意|車門|行動電話|顯示設備|瞌睡|疲勞"),
    ("超速酒駕", r"超速|酒醉|減速|危險駕駛|吸食|藥物"),
]


def cause_group(s):
    if not isinstance(s, str):
        return "不明"
    for name, pat in CAUSE_RULES:
        if re.search(pat, s):
            return name
    return "其他"


def party_type(major, gender):
    """把一位當事者轉成車種類別；乘客回傳 None（不算碰撞對象）。"""
    if pd.isna(major):
        return "無對象" if isinstance(gender, str) and gender.startswith("無或物") else "其他"
    return VEHICLE_MAP.get(major, "其他")


# ---------------------------------------------------------------- 1. 讀檔與篩選
def load_taipei():
    files = [RAW / "114年度A1交通事故資料.csv"] + sorted(RAW.glob("114年度A2交通事故資料_*.csv"))
    parts = []
    for f in files:
        df = pd.read_csv(f, dtype=str, encoding="utf-8-sig")
        df = df[df["發生年度"].str.fullmatch(r"\d{4}", na=False)]      # 去掉檔尾說明列
        df = df[df["處理單位名稱警局層"] == POLICE].reset_index(drop=True)
        # 原始資料沒有事故編號：同一事故的當事者連續排列，順位從 1 開始
        df["aid"] = f.stem + "_" + (df["當事者順位"] == "1").cumsum().astype(str)
        parts.append(df)
        print(f"  {f.name}: {len(df)} 列")
    rows = pd.concat(parts, ignore_index=True)

    # 驗證：同一個 aid 內的時間地點必須一致
    key = ["發生日期", "發生時間", "發生地點", "經度", "緯度", "死亡受傷人數"]
    assert (rows.groupby("aid")[key].nunique() == 1).all().all(), "事故分組不一致"
    return rows


# ---------------------------------------------------------------- 2. 合併成一列一事故
def build_accidents(rows):
    c_major = "當事者區分-類別-大類別名稱-車種"
    c_sub = "當事者區分-類別-子類別名稱-車種"
    rows = rows.copy()
    rows["順位"] = rows["當事者順位"].astype(int)
    is_passenger = rows[c_sub] == "乘客"
    rows["ptype"] = [party_type(m, g) for m, g in zip(rows[c_major], rows["當事者屬-性-別名稱"])]
    rows.loc[is_passenger, "ptype"] = None

    # 主要 / 次要當事者 = 排除乘客後順位最前的兩位
    parties = (rows[rows["ptype"].notna()].sort_values(["aid", "順位"])
               .groupby("aid")["ptype"].agg(list))
    first = rows[rows["順位"] == 1].set_index("aid")

    a = pd.DataFrame(index=first.index)
    dt = pd.to_datetime(first["發生日期"], format="%Y%m%d")
    a["date"] = dt.dt.strftime("%Y-%m-%d")
    a["month"] = dt.dt.month
    a["weekday"] = dt.dt.day_of_week                     # 0=週一 … 6=週日
    a["hour"] = first["發生時間"].str[:2].astype(int)
    a["lat"] = first["緯度"].astype(float).round(6)
    a["lon"] = first["經度"].astype(float).round(6)
    a["district"] = first["發生地點"].str.extract(r"^臺北市(..區)")[0].fillna("未知")
    a["cls"] = first["事故類別名稱"]
    dj = first["死亡受傷人數"].str.extract(r"死亡(\d+);受傷(\d+)").astype(int)
    a["deaths"], a["injuries"] = dj[0], dj[1]
    a["sev"] = DEATH_W * a["deaths"] + INJ_W * a["injuries"]

    p = parties.reindex(a.index)
    a["v1"] = [x[0] if isinstance(x, list) and x else "其他" for x in p]
    a["v2"] = [x[1] if isinstance(x, list) and len(x) > 1 else "無對象" for x in p]
    a.loc[a["v1"] == "無對象", "v1"] = "其他"
    a["n_parties"] = [len(x) if isinstance(x, list) else 0 for x in p]
    a["combo"] = a["v1"] + "×" + a["v2"]

    a["acc_type"] = first["事故類型及型態大類別名稱"]       # 車與車 / 人與車 / 車輛本身
    a["acc_sub"] = first["事故類型及型態子類別名稱"]        # 側撞、追撞…
    a["cause"] = first["肇因研判子類別名稱-主要"]
    a["cause_group"] = a["cause"].map(cause_group)
    a["road"] = first["道路型態大類別名稱"]                 # 交岔路 / 單路部分 / 圓環廣場
    a["road_sub"] = first["道路型態子類別名稱"]
    a["signal"] = first["號誌-號誌種類名稱"]
    a["speed_limit"] = pd.to_numeric(first["速限-第1當事者"], errors="coerce")
    a["weather"] = first["天候名稱"]
    a["light"] = first["光線名稱"]                         # 注意：台北沒有「日間自然光」，白天多記為「有照明未開啟或故障」
    a["location"] = first["發生地點"].str.replace("臺北市", "", regex=False)

    a = a.sort_values(["date", "hour"]).reset_index(drop=True)
    a.insert(0, "id", a.index)
    return a


# ---------------------------------------------------------------- 3. DBSCAN 熱點
ROAD_RE = re.compile(r"([一-鿿]{1,8}?(?:路|街|大道)(?:[一二三四五六七八]段)?)")


DISTRICT_RE = re.compile(r"(?:臺北市)?(?:中正|大同|中山|松山|大安|萬華|信義|士林|北投|內湖|南港|文山)區")


def hotspot_name(locations):
    roads = pd.Series([r for s in locations for r in set(ROAD_RE.findall(DISTRICT_RE.sub(" ", s)))])
    counts = roads.value_counts()
    # 同件數時依路名排序，避免每次執行結果不同（set 的順序受 hash 隨機化影響）
    top = [r for r, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:2]]
    return " × ".join(top) if top else locations.iloc[0]


def to_xy(lat, lon):
    lat0 = np.radians(25.05)
    return np.c_[lon * np.cos(lat0) * 111320, lat * 110574]


def build_hotspots(a):
    X = to_xy(a["lat"].values, a["lon"].values)
    labels = {}
    for eps in EPS_LIST:
        for m in MINPTS_LIST:
            labels[(eps, m)] = DBSCAN(eps=eps, min_samples=m).fit_predict(X)

    # 穩定度：每件事故在幾 % 的參數組合下被歸進某個熱點
    stab = np.mean([l >= 0 for l in labels.values()], axis=0)

    settings = {}
    for (eps, m), lab in labels.items():
        clusters = []
        for k in range(lab.max() + 1):
            idx = np.where(lab == k)[0]
            sub = a.iloc[idx]
            cx, cy = X[idx].mean(axis=0)
            d = np.hypot(X[idx, 0] - cx, X[idx, 1] - cy)
            pts = sub[["lon", "lat"]].values
            hull = []
            try:
                if len(np.unique(pts, axis=0)) >= 3:
                    hull = pts[ConvexHull(pts).vertices].round(6).tolist()
            except Exception:  # 共線時 ConvexHull 會失敗
                pass
            clusters.append({
                "id": k,
                "name": hotspot_name(sub["location"]),
                "district": sub["district"].mode().iat[0],
                "n": int(len(idx)),
                "a1": int((sub["cls"] == "A1").sum()),
                "deaths": int(sub["deaths"].sum()),
                "injuries": int(sub["injuries"].sum()),
                "lat": round(float(sub["lat"].mean()), 6),
                "lon": round(float(sub["lon"].mean()), 6),
                "radius_m": round(float(d.max()), 1),
                "stability": round(float(stab[idx].mean()), 3),
                "members": sub["id"].astype(int).tolist(),
                "hull": hull,
            })
        settings[f"e{eps}_m{m}"] = {"eps": eps, "minPts": m, "clusters": clusters}
        clustered = (lab >= 0).mean()
        print(f"  eps={eps:>2} minPts={m:>2}: {len(clusters):>3} 個熱點, 涵蓋 {clustered:.0%} 事故")
    return settings, np.round(stab, 3)


# ---------------------------------------------------------------- 4. 行政區邊界
def topo_to_geojson(topo, obj, keep):
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:  # delta 編碼 → 絕對座標
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append([round(x * sx + tx, 6), round(y * sy + ty, 6)])
        arcs.append(pts)

    def ring(idxs):
        out = []
        for i in idxs:
            seg = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(seg if not out else seg[1:])
        return out

    feats = []
    for g in topo["objects"][obj]["geometries"]:
        if not keep(g["properties"]):
            continue
        if g["type"] == "Polygon":
            coords = [ring(r) for r in g["arcs"]]
        else:
            coords = [[ring(r) for r in poly] for poly in g["arcs"]]
        props = {"district": g["properties"]["TOWNNAME"], "district_en": g["properties"]["TOWNENG"]}
        feats.append({"type": "Feature", "properties": props,
                      "geometry": {"type": g["type"], "coordinates": coords}})
    return {"type": "FeatureCollection", "features": feats}


# ---------------------------------------------------------------- 5. 給組員 index.html 的格式
# 組員的 VEHICLES = ["機車","小客車","大貨車/公車","行人","腳踏車","其他"]
WEB_VEHICLE = {"機車": "機車", "小客車": "小客車", "大型車": "大貨車/公車", "行人": "行人",
               "自行車": "腳踏車", "小貨車": "其他", "其他": "其他", "無對象": "其他"}


def web_hotspots(clusters, with_members=False):
    """DBSCAN 結果 → 網頁用熱點清單（依件數排序編號 H1, H2, …）與「事故 id → 熱點 id」對照。"""
    clusters = sorted(clusters, key=lambda c: -c["n"])
    hs_of = {}
    hs_list = []
    m_per_deg_lon = 111320 * np.cos(np.radians(25.05))
    for i, c in enumerate(clusters, 1):
        hid = f"H{i}"
        for m in c["members"]:
            hs_of[m] = hid
        h = {
            "id": hid, "name": f"{hid} {c['name']}", "district": c["district"],
            "lon": c["lon"], "lat": c["lat"],
            "radius": round(c["radius_m"] / m_per_deg_lon, 6),  # 組員的 radius 單位是經度
            "radius_m": c["radius_m"], "n": c["n"], "a1": c["a1"],
            "deaths": c["deaths"], "injuries": c["injuries"], "stability": c["stability"],
        }
        if with_members:
            h["members"] = c["members"]
        hs_list.append(h)
    return hs_list, hs_of


def export_web(a, settings, setting_key):
    out = WEB
    hs_list, hs_of = web_hotspots(settings[setting_key]["clusters"])
    recs = [{
        "id": int(r.id), "lon": r.lon, "lat": r.lat, "day": int(r.weekday), "hour": int(r.hour),
        "v1": WEB_VEHICLE[r.v1], "v2": WEB_VEHICLE[r.v2],
        "deaths": int(r.deaths), "injuries": int(r.injuries),
        "hotspot_id": hs_of.get(int(r.id)),
        "cls": r.cls, "district": r.district, "cause_group": r.cause_group, "road": r.road,
    } for r in a.itertuples()]
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    (out / "accidents.json").write_text(dump(recs), encoding="utf-8")
    (out / "hotspots.json").write_text(dump(hs_list), encoding="utf-8")

    # T4：30 組參數各自的熱點（含成員），前端滑桿切換用
    params = {"eps_list": EPS_LIST, "minpts_list": MINPTS_LIST, "default": setting_key,
              "settings": {k: web_hotspots(v["clusters"], with_members=True)[0]
                           for k, v in settings.items()}}
    (out / "hotspots_params.json").write_text(dump(params), encoding="utf-8")


# ---------------------------------------------------------------- main
def main():
    global RAW
    ap = argparse.ArgumentParser(description="CRASH 資料前處理")
    ap.add_argument("--raw", type=Path, default=RAW, help="原始 A1/A2 CSV 所在資料夾（預設 data/raw）")
    RAW = ap.parse_args().raw
    if not (RAW / "114年度A1交通事故資料.csv").exists():
        raise SystemExit(f"找不到 {RAW / '114年度A1交通事故資料.csv'}，請把原始 CSV 放進 data/raw/ 或用 --raw 指定")
    OUT.mkdir(parents=True, exist_ok=True)

    print("1. 讀取並篩選台北市 …")
    rows = load_taipei()
    print(f"   共 {len(rows)} 位當事者")

    print("2. 合併成一列一事故 …")
    a = build_accidents(rows)
    print(f"   共 {len(a)} 件事故（A1 {int((a.cls == 'A1').sum())} 件，"
          f"死亡 {a.deaths.sum()} 人，受傷 {a.injuries.sum()} 人）")

    print("3. DBSCAN 熱點 …")
    settings, stab = build_hotspots(a)
    a["stability"] = stab

    print("4. 行政區邊界 …")
    topo = json.loads(GEO.read_text(encoding="utf-8"))
    geo = topo_to_geojson(topo, "towns", lambda p: p["COUNTYNAME"] == CITY_GEO)
    assert len(geo["features"]) == 12, f"台北應有 12 區，拿到 {len(geo['features'])}"

    # ---------- 輸出
    a.to_csv(OUT / "accidents.csv", index=False, encoding="utf-8")
    meta = {
        "source": "政府資料開放平臺：114年度 A1/A2 交通事故資料（臺北市政府警察局處理）",
        "n_accidents": int(len(a)),
        "eps_list": EPS_LIST, "minpts_list": MINPTS_LIST,
        "default_setting": "e50_m15",
        "severity_default": {"death": DEATH_W, "injury": INJ_W},
        "vehicle_order": ["機車", "小客車", "小貨車", "大型車", "自行車", "行人", "其他", "無對象"],
        "cause_order": [n for n, _ in CAUSE_RULES] + ["其他"],
    }
    (OUT / "hotspots_all_params.json").write_text(
        json.dumps({"meta": meta, "settings": settings}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")
    (WEB / "taipei_districts.geojson").write_text(
        json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    export_web(a, settings, meta["default_setting"])

    print("\n輸出：")
    for f in [WEB / "accidents.json", WEB / "hotspots.json", WEB / "hotspots_params.json",
              WEB / "taipei_districts.geojson",
              OUT / "accidents.csv", OUT / "hotspots_all_params.json"]:
        print(f"  {str(f.relative_to(ROOT)):40s} {f.stat().st_size / 1e6:6.2f} MB")


if __name__ == "__main__":
    main()
