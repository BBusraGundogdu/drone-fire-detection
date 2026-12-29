# -*- coding: utf-8 -*-
"""
================================================================================
DRON ERKEN YANGIN TESPIT - KTSDP (Kayan Ufuk)  --  V26 HAVA REJIMI ENTEGRASYONU
================================================================================
V16 tabanindan farklari (hepsi [V26] etiketiyle isaretlenmistir):

  1. weather.py modulu import edildi.
  2. Config'e hava rejimi ayarlari eklendi (WEATHER_*).
  3. solve_block'a iki yeni parametre: no_fly, energy_scale.
  4. Ucus disi bloklarda x ve visit degiskenlerinin ust siniri 0'a cekiliyor.
  5. Kenar enerjisi energy_scale ile carpiliyor (non-lineer ruzgar cezasi).
  6. Ana dongude her bloga kendi max_interval sozlugu geciriliyor.
  7. YENI: hex bazli GERCEK slack yakalaniyor -> ihlal metrigi artik
     ortalama-aralik tahminine degil, tau profiline dayaniyor.
  8. YENI: normalize edilmis gecikme metrigi (dilim basina ortalama asim).

V27 ([V27] etiketli) -- MATEMATIK V26 ILE BIREBIR AYNI:
  1. Cozucu: Gurobi (SolverModel adaptoru; model tek yerde yazilir).
  2. Ucus disi blokta x/visit dogrudan ub=0 ile yaratilir (esdeger).
  3. Cozucu/lisans hatasi (SolverError) ilk blokta kosumu DURDURUR; 12 blogu
     bosuna denemez. Blok olursuzlugu ise eskisi gibi recovery'ye gider.
  4. blok_ozet.csv'ye cozucu, durum, gap, dual_bound, kurulum suresi.
  5. SICAK BASLANGIC (WARM_START): her blokta acgozlu devriye sezgiseli
     (basit kural) olurlu bir plan uretir, Gurobi onu iyilestirir.
     44 hucre Kol A: baslangic plani olmadan 9.925, planla 2.100 dk-dilim.

MATEMATIK DEGISMEDI. Kisit (4.x) tau[i,t] <= max_interval[i] + slack[i,t]
aynen durur; yalnizca sag taraftaki parametre bloga bagli hale gelmistir.

ABLASYON KOLLARI  [V27: Config.KOL ile tek satirdan secilir]
  Kol A (temel)     : KOL = "A"  -> WEATHER_ENABLED = False
  Kol B (rejim)     : KOL = "B"  -> WEATHER_ENABLED = True,  ENERGY_KAPPA = 0.0
  Kol C (tam)       : KOL = "C"  -> WEATHER_ENABLED = True,  ENERGY_KAPPA = 0.8
  Ciktilar sonuclar/<olcek>hex/<etiket>/ altina yazilir; etiket kol ve gunu
  icerir (kolA, kolB_normal_yaz, kolC_2025-08-14 ...), kollar birbirinin
  ustune yazmaz.
================================================================================
"""

import os

import pandas as pd
import numpy as np
# gurobipy burada import EDILMEZ; SolverModel icinde yuklenir.
import math
import time as timer
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.lines import Line2D

import weather as wx          # [V26]
import proje_ayarlari as PA   # [V27] istasyonlar, veri yollari, dron dagilimi


HEX_SCALE = "44"   # "44" | "110" | "340"   -> once 44'te dogrulayin
# [V28] Betikler (olcek_kosum.py) olcegi KTSDP_OLCEK ortam degiskeniyle secer;
# degisken yoksa yukaridaki deger gecerli.
HEX_SCALE = os.environ.get("KTSDP_OLCEK", HEX_SCALE)
assert HEX_SCALE in ("44", "110", "340"), f"Gecersiz olcek: {HEX_SCALE}"

# Tum yollar bu scriptin bulundugu klasore GORELI (proje_ayarlari.py).
SCRIPT_DIR = PA.ROOT

# Solver ayarlari da olcege gore (bunlar matematik degil, ham solver tuning):
_SCALE_SOLVER = {
    "44":  {"K_HEX_NEIGHBORS": 8,  "TIME_LIMIT": 300,  "MIP_GAP": 0.15, "STATION_LIMIT_PCT": 4.0},
    "110": {"K_HEX_NEIGHBORS": 10, "TIME_LIMIT": 600,  "MIP_GAP": 0.20, "STATION_LIMIT_PCT": 3.5},
    "340": {"K_HEX_NEIGHBORS": 12, "TIME_LIMIT": 1200, "MIP_GAP": 0.25, "STATION_LIMIT_PCT": 2.5},
}


class Config:
    # ---- YOLLAR (olcege gore otomatik) ------------------------------------
    HEX_CSV    = PA.RISK_CSV[HEX_SCALE]
    # [V27] Taban klasor; main() sonuna kol/gun etiketini ekler.
    OUTPUT_DIR = os.path.join(PA.SONUC_DIR, f"{HEX_SCALE}hex")
    SCALE_NAME = HEX_SCALE

    # ---- ISTASYONLAR (k-means + risk-agirlikli centroid) ------------------
    # [V26] Duzeltilmis risk haritasiyla yeniden hesaplandi
    # (340 hucre, k-ortalamalar k=3 + risk-agirlikli cografi merkez).
    # Eski degerler: S1 38.188180/26.779120, S2 38.179069/26.784845,
    #                S3 38.188075/26.791065
    # [V27] Koordinatlar proje_ayarlari.py'de (tek kaynak).
    STATIONS = [{"id": s["id"], "lat": s["lat"], "lon": s["lon"]}
                for s in PA.STATIONS]

    # ---- DRONLAR ----------------------------------------------------------
    # [V27] 44: 7 dron (V26 ile ayni). 110: 9 dron 3-3-3 (tez Pareto-optimal;
    # UGKA 110 karsilastirmasi bunu bekler). Degistirmek icin proje_ayarlari.
    DRONES_HOME = dict(PA.DRONES_HOME.get(HEX_SCALE, PA.DRONES_HOME["44"]))

    # ---- BATARYA (DJI Matrice 30T) ----------------------------------------
    E_CAP    = 100.0
    E_MIN    = 20.0
    D_FLIGHT = 2.0
    D_HOVER  = 2.2
    C_RATE   = 1.6
    V_CRUISE = 15.0
    E_DEP    = 60.0
    HOVER_TIME_MIN = 1.0

    # ---- BLOK SONU ENERJI ESIGI -------------------------------------------
    E_BLOCK_END = 60.0

    # ---- ZAMAN ------------------------------------------------------------
    DELTA_T     = 10
    BLOCK_HOURS = 2
    TOTAL_HOURS = 24

    # ---- SARJ -------------------------------------------------------------
    CAP_S  = 10
    S_WAIT = 1

    # ---- PERIYODIK DENETIM (TABAN degerler) -------------------------------
    MAX_INTERVAL_HIGH = 180
    MAX_INTERVAL_LOW  = 360
    TAU_BUFFER        = 240

    # ---- KENAR FILTRELEME -------------------------------------------------
    K_HEX_NEIGHBORS    = _SCALE_SOLVER[HEX_SCALE]["K_HEX_NEIGHBORS"]
    STATION_LIMIT_PCT  = _SCALE_SOLVER[HEX_SCALE]["STATION_LIMIT_PCT"]

    # ---- CEVRIM -----------------------------------------------------------
    RETURN_HOME_EVERY_BLOCK = True

    # ---- AMAC FONKSIYONU AGIRLIKLARI --------------------------------------
    ALPHA = 1.0
    BETA  = 10.0
    GAMMA = 5.0

    # ---- COZUCU [V27] ------------------------------------------------------
    # Gurobi (gecerli lisans gerekir: gurobi.lic)
    SOLVER               = "gurobi"

    TIME_LIMIT_PER_BLOCK = _SCALE_SOLVER[HEX_SCALE]["TIME_LIMIT"]
    MIP_GAP              = _SCALE_SOLVER[HEX_SCALE]["MIP_GAP"]
    VERBOSE              = False

    # Gap tanimi: |bound-obj|/|obj| (Gurobi)
    GAP_DEFINITION       = "gurobi"

    MIP_FOCUS            = 2
    HEURISTICS_PCT       = 0.30
    # [V28] Gurobi bellek korumasi (110+ hucrede "Out of memory" goruldu).
    # Arama agaci bu boyutu asinca dugumler diske yazilir. Yine de bellek
    # biterse blok once tek is parcacigiyla, sonra yalniz kok dugumde yeniden
    # denenir (koşum durmaz).
    GUROBI_NODEFILE_GB   = 0.5
    GUROBI_SOFT_MEM_GB   = None   # [V28] KAPALI: 4 GB'ta 110/15'te Gurobi ~100 s'de duruyordu
                                  # (yalniz baslangic plani donuyordu). Gerekirse GB yazin.

    # Sicak baslangic: her blokta acgozlu devriye sezgiseli (basit kural)
    # olurlu bir plan uretir, Gurobi onu iyilestirir. Model DEGISMEZ.
    # Rapordaki Gurobi sonuclari baslangic planiyla alinmistir.
    WARM_START           = True


    # [V28] UC MALIYET (terminal cost) -- danisman onayi (Aralik 2026)
    # Kayan ufuk her blogu tek basina cozdugu icin bir sonraki blogun daha sikı
    # olacagini (rejim gecisi) ya da ucus yasagi gelecegini bilmez. Acikken blok
    # sonunda her hucre icin
    #     tau[i, son] <= hedef_i + uc_asim_i ,  uc_asim_i >= 0
    #     amac += BETA * UC_AGIRLIK * risk_i * uc_asim_i
    # hedef_i = sonraki UCUSA ACIK blogun siniri - (araya giren ucus disi blok
    # sayisi x 120 dk), en az 0. Son blokta / ucus disi blokta / gunde ucusa acik
    # blok kalmadiysa uc maliyet yok. Blok uzunlugu ve diger kisitlar DEGISMEZ.
    # UC_AGIRLIK: asimin sonraki blokta kac 10 dk'lik dilim surecegi varsayimi
    # (en az 2: dron en erken 1. dilimde ziyaret edebilir).
    UC_MALIYET           = False
    UC_AGIRLIK           = 6.0

    # [V29] ZIYARET ODULU -- "ilk": odul her hucrenin blok icindeki ILK
    # ziyaretine verilir (ilk_i <= sum_{d,t} visit[d,i,t], 0 <= ilk_i <= 1;
    # amac -= GAMMA * sum_i risk_i * ilk_i). Ayni hucrede beklemek odul
    # getirmez; ziyaret sikligini gecikme cezasi (BETA) ve uc maliyet belirler.
    # "her": eski davranis (her ziyaret dilimi odullendirilir; V28 ve oncesi).
    ZIYARET_ODULU        = "ilk"

    # [V29] SADECE KURAL: cozucu iyilestirme yapmaz; her blokta yalnizca
    # baslangic plani (en uzun suredir ziyaretsiz riskli hucreye git kurali)
    # kullanilir. Karsilastirma yontemi olarak ("basit kural" vs MILP vs ALNS).
    # Cozucu ilk gecerli cozumde (= baslangic plani) durur. Etikete "_kural".
    SADECE_KURAL         = False
    # [V29] ALNS: {blok_idx: {hex: carpan}} -- kuralin oncelik puanini carpar.
    # alns_v29.py doldurur; bos ise kural aynen uygulanir. Etikete "_alns".
    ONCELIK              = None

    # ======================================================================
    # [V26] HAVA REJIMI
    # ======================================================================
    # [V27] Ablasyon kolu. "A" | "B" | "C" -> WEATHER_ENABLED ve ENERGY_KAPPA
    # asagidaki degerlerin USTUNE yazilir. None -> asagidaki degerler aynen.
    KOL             = "A"
    # Kol C: > 0 olmasi yeter. weather.py ENERGY_MODEL="otomatik" iken Kol C
    # Zeng-M30T guc modelini kullanir; KAPPA degeri yalniz ENERGY_MODEL="kappa"
    # (duyarlilik analizi) seciliyse etkilidir.
    KAPPA_KOL_C     = 0.8

    WEATHER_ENABLED = True

    # [V27] Rapor icin GERCEK tarih ("csv"). Once bir kez:
    #   python hava_hazirla.py   -> secilen_gunler.csv (dusuk/normal/yuksek/kritik)
    # "sentetik" yalniz kod testi icindir (FWI baslangic kodlari varsayimdir).
    WEATHER_MODE    = "csv"             # "csv" | "sentetik"
    WEATHER_ARKETIP = "normal_yaz"      # sentetik: kis | normal_yaz | sicak_meltem | asiri
    WEATHER_CSV     = os.path.join(SCRIPT_DIR, "seferihisar_hava.csv")
    WEATHER_DATE    = "2025-08-14"      # YER TUTUCU -- secilen_gunler.csv'den secin
    W_NOFLY         = None              # [V27] ucus yasagi esigi (m/s, 100 m ruzgari blok maks.)
    # [V29] Rejim carpani duyarliligi: None -> weather.py varsayilani
    # (dusuk 1.6, normal 1.0, yuksek 0.7, kritik 0.5). Ornek:
    # REJIM_K = {"dusuk": 2.0, "yuksek": 0.55, "kritik": 0.35}; REJIM_ADI = "siki"
    REJIM_K         = None
    REJIM_ADI       = None
                                        # None -> weather.py varsayilani (10.0). Duyarlilik icin
                                        # ruzgar_duyarlilik.py 9.25 / 12 dener.

    # Non-lineer enerji cezasi katsayisi (0 = kapali)
    ENERGY_KAPPA    = 0.0

    # ---- CIKTI ------------------------------------------------------------
    EXPORT_CSV           = True
    EXPORT_PNG           = True
    EXPORT_BLOCK_DETAILS = True

    @property
    def N_BLOCKS(self):
        return self.TOTAL_HOURS // self.BLOCK_HOURS

    @property
    def BLOCK_LEN(self):
        return self.BLOCK_HOURS * 60 // self.DELTA_T


# ==============================================================================
# VERI YUKLEME
# ==============================================================================
def load_data(cfg):
    df = pd.read_csv(cfg.HEX_CSV)
    df.columns = df.columns.str.strip().str.replace("\ufeff", "")
    df = df.sort_values("id").reset_index(drop=True)

    lat_ref   = df["Latitude"].mean()
    lon_ref   = df["Longitude"].mean()
    m_per_lon = 111_000 * math.cos(math.radians(lat_ref))

    coords, risks, hex_ids = {}, {}, []
    for _, row in df.iterrows():
        hid = f"H{int(row['id'])}"
        coords[hid] = (
            (row["Longitude"] - lon_ref) * m_per_lon,
            (row["Latitude"]  - lat_ref) * 111_000,
        )
        risks[hid] = float(row["TOPLAM_RISK"])
        hex_ids.append(hid)

    for st in cfg.STATIONS:
        coords[st["id"]] = (
            (st["lon"] - lon_ref) * m_per_lon,
            (st["lat"] - lat_ref) * 111_000,
        )

    stn_ids = [st["id"] for st in cfg.STATIONS]
    return coords, risks, hex_ids, stn_ids, lat_ref, lon_ref, m_per_lon


def compute_geometry(coords, V, cfg):
    tau_step, travel_energy = {}, {}
    for i in V:
        for j in V:
            if i == j:
                continue
            xa, ya = coords[i]
            xb, yb = coords[j]
            d_m   = math.hypot(xa - xb, ya - yb)
            t_min = d_m / cfg.V_CRUISE / 60.0   # dakika
            tau_step[(i, j)]      = max(1, math.ceil(t_min / cfg.DELTA_T))
            travel_energy[(i, j)] = cfg.D_FLIGHT * t_min
    return tau_step, travel_energy


def range_filter(V, travel_energy, hex_ids, stn_ids, cfg):
    """
    [V26 NOTU] Kenar kumesi TABAN enerjiyle hesaplanir; energy_scale burada
    UYGULANMAZ. Aksi halde topoloji bloktan bloga degisir ve A/B/C kollari
    karsilastirilamaz hale gelir.
    """
    edges = set()

    # 1. Hex-to-hex: k-NN
    for i in hex_ids:
        outgoing = sorted(
            [(j, travel_energy[(i, j)]) for j in hex_ids if j != i],
            key=lambda x: x[1]
        )
        for j, _ in outgoing[:cfg.K_HEX_NEIGHBORS]:
            edges.add((i, j))

    for s in stn_ids:
        for h in hex_ids:
            if travel_energy[(s, h)] <= cfg.STATION_LIMIT_PCT:
                edges.add((s, h))
            if travel_energy[(h, s)] <= cfg.STATION_LIMIT_PCT:
                edges.add((h, s))

    return sorted(edges)      # [V29] sabit sira: sonuclar her kosumda ayni (tekrarlanabilirlik)


def compute_max_interval(risks_dict, hex_ids, cfg):
    """TABAN max_interval. Hava rejimi carpani bunun uzerine uygulanir."""
    risk_min  = min(risks_dict.values())
    risk_max  = max(risks_dict.values())
    ref = getattr(cfg, "RISK_ARALIGI", None)      # [V29] bolge kosumu: 340'in
    if ref:                                        # ortak risk araligi kullanilir
        risk_min, risk_max = float(ref[0]), float(ref[1])
    risk_span = risk_max - risk_min if risk_max > risk_min else 1.0

    max_interval = {}
    for i in hex_ids:
        r = risks_dict[i]
        norm = (risk_max - r) / risk_span         # 0=en yuksek risk, 1=en dusuk
        max_interval[i] = (cfg.MAX_INTERVAL_HIGH +
                           (cfg.MAX_INTERVAL_LOW - cfg.MAX_INTERVAL_HIGH) * norm)
    return max_interval, risk_min, risk_max


# ==============================================================================
# [V26] HAVA PROFILI KURULUMU
# ==============================================================================
def setup_weather(cfg, hex_ids, base_max_interval):
    """
    Donus: MI, REG, NOFLY, SCALE, etiket
      MI    : {(hex, blok): dakika}
      REG   : {blok: rejim_adi}
      NOFLY : {blok: bool}
      SCALE : {blok: enerji_carpani}
    """
    n_blocks = cfg.N_BLOCKS

    if not cfg.WEATHER_ENABLED:
        MI    = {(i, b): base_max_interval[i]
                 for i in hex_ids for b in range(n_blocks)}
        REG   = {b: "statik" for b in range(n_blocks)}
        NOFLY = {b: False for b in range(n_blocks)}
        SCALE = {b: 1.0 for b in range(n_blocks)}
        return MI, REG, NOFLY, SCALE, "yok (statik referans - Kol A)"

    wcfg = wx.WeatherConfig()
    wcfg.BLOCK_HOURS  = cfg.BLOCK_HOURS
    wcfg.N_BLOCKS     = n_blocks
    wcfg.V_CRUISE     = cfg.V_CRUISE
    wcfg.ENERGY_KAPPA = cfg.ENERGY_KAPPA
    if getattr(cfg, "W_NOFLY", None) is not None:          # [V27] duyarlilik
        wcfg.W_NOFLY = float(cfg.W_NOFLY)
    if getattr(cfg, "REJIM_K", None):                      # [V29] duyarlilik
        wcfg.K = dict(wx.WeatherConfig.K, **cfg.REJIM_K)

    if cfg.WEATHER_MODE == "sentetik":
        df_h = wx.make_synthetic_day(cfg.WEATHER_ARKETIP)
        secim_tarihi = None
        etiket = f"sentetik / {cfg.WEATHER_ARKETIP}"
    else:
        df_h = wx.load_hourly_csv(cfg.WEATHER_CSV)
        secim_tarihi = cfg.WEATHER_DATE
        etiket = f"gercek / {cfg.WEATHER_DATE}"

    blocks_df = wx.annotate_regimes(
        wx.build_day_blocks(df_h, secim_tarihi, wcfg), wcfg)

    MI, REG, NOFLY, SCALE = wx.build_block_max_interval(
        base_max_interval, blocks_df, wcfg)

    wx.print_day_summary(blocks_df, base_max_interval, wcfg)
    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)
    wx.export_regime_csv(blocks_df,
                         os.path.join(cfg.OUTPUT_DIR, "hava_rejimi.csv"), wcfg)

    kol = "Kol C (rejim + non-lineer enerji)" if cfg.ENERGY_KAPPA > 0 \
          else "Kol B (yalniz rejim)"
    return MI, REG, NOFLY, SCALE, f"{etiket}  [{kol}]"


# ==============================================================================
# COZUCU ADAPTORU  (Gurobi)
# ==============================================================================
# Modelin matematigi solve_block icinde TEK yerde yazilidir; bu adaptor
# "degisken ekle / kisit ekle / coz / deger oku" cagrilarini Gurobi'ye iletir.
# Gap tanimi: |bound - obj| / |obj| (Gurobi).

class SolverError(RuntimeError):
    """Lisans / kurulum / cozucu ici hata. Blok olursuzlugundan farklidir:
    kalan bloklari denemek anlamsizdir, kosum durdurulur."""


class SolverModel:
    """Gurobi icin ince arayuz."""

    def __init__(self, solver, name, cfg):
        self.solver = solver.lower()
        if self.solver != "gurobi":
            raise SolverError(f"Desteklenmeyen SOLVER: {solver!r} (yalnizca 'gurobi')")
        self.cfg = cfg
        self.build_start = timer.time()
        try:
            import gurobipy as gp
            from gurobipy import GRB
        except ImportError as e:
            raise SolverError(f"gurobipy kurulu degil (pip install gurobipy): {e}")
        self.gp, self.GRB = gp, GRB
        try:
            self.m = gp.Model(name)          # lisans hatasi burada atilir
        except gp.GurobiError as e:
            raise SolverError(f"Gurobi lisans/baslatma hatasi: {e}")
        self.m.Params.OutputFlag = 1 if cfg.VERBOSE else 0
        self.m.Params.TimeLimit  = cfg.TIME_LIMIT_PER_BLOCK
        self.m.Params.MIPGap     = cfg.MIP_GAP
        self.m.Params.MIPFocus   = cfg.MIP_FOCUS
        self.m.Params.Heuristics = cfg.HEURISTICS_PCT
        for p, v in (("NodefileStart", getattr(cfg, "GUROBI_NODEFILE_GB", None)),
                     ("SoftMemLimit", getattr(cfg, "GUROBI_SOFT_MEM_GB", None))):
            if v:
                try:
                    self.m.setParam(p, float(v))
                except Exception:
                    pass                     # eski Gurobi surumu: yok say
        self.bellek_yeniden = 0
        if getattr(cfg, "SADECE_KURAL", False):           # [V29]
            self.m.Params.SolutionLimit = 1
        self.quicksum = gp.quicksum

    # ---- Model kurulumu ------------------------------------------------------
    def binary(self, name, ub=1):
        return self.m.addVar(vtype=self.GRB.BINARY, ub=ub, name=name)

    def cont(self, name, lb=0.0, ub=None):
        return self.m.addVar(lb=lb, ub=self.GRB.INFINITY if ub is None else ub,
                             name=name)

    def add(self, cons, name):
        return self.m.addConstr(cons, name=name)

    def minimize(self, expr):
        self.m.setObjective(expr, self.GRB.MINIMIZE)

    def set_start(self, pairs):
        """Baslangic (sicak) cozum. pairs: [(degisken, deger), ...];
        verilmeyen degiskenler 0 kabul edilir."""
        for v, val in pairs:
            v.Start = val
        return True

    # ---- Cozum ---------------------------------------------------------------
    def optimize(self):
        self.build_time = timer.time() - self.build_start
        yedek_ayarlar = [{"Threads": 1, "NodefileStart": 0.1},   # 1. tekrar
                         {"Threads": 1, "NodeLimit": 0}]          # 2. yalniz kok
        t_bas = timer.time()
        limit = float(self.m.Params.TimeLimit)
        while True:
            try:
                self.m.optimize()
                return
            except self.gp.GurobiError as e:
                if "out of memory" not in str(e).lower() or not yedek_ayarlar:
                    hata = e
                    break
                self.bellek_yeniden += 1
                print(f"  [BELLEK] Gurobi bellegi yetmedi; blok daha az bellekle "
                      f"yeniden deneniyor ({self.bellek_yeniden}/2)...")
                for p, v in yedek_ayarlar.pop(0).items():
                    self.m.setParam(p, v)
                self.m.setParam("TimeLimit", max(60.0, limit - (timer.time() - t_bas)))
        msg = str(hata)
        if "size-limited" in msg or "license" in msg.lower():
            raise SolverError(
                "Gurobi tam lisansi bulunamadi; yalnizca pip ile gelen "
                "kisitli lisans var (2.000 degisken/kisit). Lisans dosyasini "
                f"(gurobi.lic) kontrol edin. [Gurobi: {msg}]")
        raise hata

    @property
    def n_sols(self):
        return self.m.SolCount

    @property
    def runtime(self):
        return self.m.Runtime

    @property
    def obj(self):
        return self.m.ObjVal

    @property
    def gap(self):
        return self.m.MIPGap

    @property
    def gap_native(self):
        return self.m.MIPGap

    @property
    def dual_bound(self):
        return self.m.ObjBound

    def val(self, v):
        return v.X

    @property
    def status_text(self):
        return {2: "OPTIMAL", 3: "INFEASIBLE", 4: "INF_OR_UNBD", 5: "UNBOUNDED",
                9: "TIME_LIMIT", 11: "INTERRUPTED",
                13: "SUBOPTIMAL", 8: "NODE_LIMIT", 10: "SOLUTION_LIMIT",
                17: "MEM_LIMIT"}.get(self.m.Status, f"STATUS_{self.m.Status}")

    @property
    def is_infeasible(self):
        return self.status_text == "INFEASIBLE"

    # ---- Teshis --------------------------------------------------------------
    def write(self, path):
        self.m.write(path)

    def iis_constraint_names(self, write_path=None):
        """Olursuz modelde cakisan kisitlarin adlari (IIS)."""
        self.m.computeIIS()
        if write_path:
            self.m.write(write_path)              # .ilp
        return [c.ConstrName for c in self.m.getConstrs() if c.IISConstr]


# ==============================================================================
# [V27] SICAK BASLANGIC: ACGOZLU DEVRIYE SEZGISELI
# ==============================================================================
# Bu sezgisel her blok icin OLURLU bir devriye plani uretir ve
# cozucuye baslangic cozumu olarak verilir; cozucu onu iyilestirir.
# MODEL DEGISMEZ: yalnizca cozucunun arama baslangic noktasi verilir.
#
# Uyulan kisitlar (solve_block ile ayni): tek konum, kenar listesi, hucre
# carpismasi, kenar takasi, tek eylem, E >= E_MIN, istasyondan kalkista
# E >= E_DEP, istasyon soket sayisi (CAP_S), S_WAIT (bir drona iki ardisik dilimde sarj yok; baska bir dron
# kalkarken o ve sonraki dilimde sarj yok), blok sonunda evde ve
# E >= E_BLOCK_END (son blokta E = E_CAP), ucus disi blokta hareket yok.

def greedy_start(cfg, V, hex_ids, stn_ids, DRONES, home, travel_energy, allowed,
                 start_loc, start_E, start_tau, risks_dict, max_interval,
                 is_final_block, no_fly=False, energy_scale=1.0, prio=None):
    """Olurlu plan bulana kadar giderek daha temkinli dener:
    pay=1 (tam devriye), 2 ve 4 (donuste soket rekabeti icin daha cok sarj
    payi), son care: dronlar istasyonda kalir (ucus disi blok gibi)."""
    for pay in (1, 2, 4):
        g = _greedy_once(cfg, V, hex_ids, stn_ids, DRONES, home, travel_energy,
                         allowed, start_loc, start_E, start_tau, risks_dict,
                         max_interval, is_final_block, no_fly, energy_scale, pay, prio)
        if g is not None:
            return g
    return _greedy_once(cfg, V, hex_ids, stn_ids, DRONES, home, travel_energy,
                        allowed, start_loc, start_E, start_tau, risks_dict,
                        max_interval, is_final_block, True, energy_scale, 1, prio)


def _greedy_once(cfg, V, hex_ids, stn_ids, DRONES, home, travel_energy, allowed,
                 start_loc, start_E, start_tau, risks_dict, max_interval,
                 is_final_block, no_fly, energy_scale, pay, prio=None):
    T_LEN = cfg.BLOCK_LEN
    prio = prio or {}                                 # [V29] ALNS oncelik carpanlari
    CH = cfg.C_RATE * cfg.DELTA_T                     # dilim basina sarj (%)
    HOV = cfg.D_HOVER * cfg.HOVER_TIME_MIN            # ziyaret basina enerji
    target = cfg.E_CAP if is_final_block else cfg.E_BLOCK_END
    allowed_set = set(allowed)
    nbr = {i: [j for (a, j) in allowed if a == i and j in risks_dict] for i in hex_ids}

    def c(i, j):
        return energy_scale * travel_energy[(i, j)]

    def charges_possible(t_arr):
        # Eve t_arr'da varan dron [t_arr, T_LEN-1] araliginda iki dilimde bir
        # sarj; pay > 1 ise soket rekabeti icin bunun yalniz 1/pay'i varsayilir
        return max(0, (T_LEN - t_arr + 1) // 2) // pay

    def finish_ok(t_arr, e_arr):
        if t_arr > T_LEN or e_arr < cfg.E_MIN:
            return False
        return min(cfg.E_CAP, e_arr + CH * charges_possible(t_arr)) >= target - 1e-6

    pos = {d: start_loc[d] for d in DRONES}
    E = {d: float(start_E[d]) for d in DRONES}
    tau = {i: min(float(start_tau.get(i, 0.0)), 1400.0) for i in hex_ids}
    last_charge = {d: -10 for d in DRONES}
    state = {d: "ev" for d in DRONES}                 # ev | yeni_vardi | ziyaret_etti | donus
    departed = {d: False for d in DRONES}
    dep_times = {s: set() for s in stn_ids}

    x_on, at_on, visit_on, chg_on = set(), set(), set(), set()
    E_val, ovf_val, tau_val, slack_val = {}, {}, {}, {}
    for d in DRONES:
        at_on.add((d, pos[d], 0))
        E_val[(d, 0)] = E[d]
    for i in hex_ids:
        tau_val[(i, 0)] = tau[i]

    def score(j, t):
        # risk agirlikli "gecikmislik": varis aninda tau / izin verilen aralik
        return (prio.get(j, 1.0) * risks_dict[j] * (tau[j] + 10.0)
                / max(max_interval[j], 1.0))

    for t in range(T_LEN):
        # t+1'de dolu hucreler. Ayrilan dronun hucresi de dolu sayilir (silinmez);
        # boylece ayni dilimde oraya baska dron giremez, kenar takasi olusmaz.
        occ_next = {pos[d] for d in DRONES if pos[d] in risks_dict}
        reserved = set()
        visited_now = set()
        act = {}
        for d in DRONES:
            p, e = pos[d], E[d]
            s_home = home[d]
            if p in stn_ids:
                n_soket = sum(1 for dd in DRONES if act.get(dd) == ("charge", p))
                can_charge = (t - last_charge[d] >= 2 and e < cfg.E_CAP - 1e-9
                              and n_soket < cfg.CAP_S
                              and not any(tt in dep_times[p] for tt in (t, t - 1)))
                if (not no_fly and not departed[d] and p == s_home and e >= cfg.E_DEP
                        and t <= T_LEN - 3):
                    # yalniz eve DOGRUDAN donus kenari olan hucreler (110/340'ta
                    # uzak hucrelerin istasyon kenari yoktur; onlari cozucu ekler)
                    cands = sorted((j for j in hex_ids if (p, j) in allowed_set
                                    and (j, s_home) in allowed_set
                                    and j not in occ_next and j not in reserved),
                                   key=lambda j: -score(j, t))
                    ok = None
                    for j in cands:
                        e1 = e - c(p, j)
                        if finish_ok(t + 3, e1 - HOV - c(j, s_home)):
                            ok = j
                            break
                    if ok is not None:
                        # bu dilimde ayni istasyonda sarj karari verilmis dron varsa
                        # kalkis S_WAIT kisitini bozar (t+1 icin can_charge bakar)
                        if not any(act.get(dd) == ("charge", p) for dd in DRONES if dd != d):
                            act[d] = ("move", p, ok)
                            reserved.add(ok); occ_next.add(ok)
                            departed[d] = True
                            dep_times[p].add(t)
                            continue
                act[d] = ("charge", p) if can_charge else ("idle", p)
                continue
            # --- hucredeyken ---
            if state[d] == "yeni_vardi":
                if finish_ok(t + 2, e - HOV - c(p, s_home)):
                    act[d] = ("visit", p)
                    continue
                act[d] = ("move", p, s_home)
                continue
            # ziyaret etti -> devam mi, donus mu?
            best = None
            for j in sorted((j for j in nbr[p] if (j, s_home) in allowed_set
                             and j not in occ_next and j not in reserved),
                            key=lambda j: -score(j, t)):
                if finish_ok(t + 3, e - c(p, j) - HOV - c(j, s_home)):
                    best = j
                    break
            if best is not None:
                act[d] = ("move", p, best)
                occ_next.add(best); reserved.add(best)
            else:
                act[d] = ("move", p, s_home)

        # --- eylemleri uygula ---
        for d in DRONES:
            a = act[d]
            e = E[d]
            charge = 0.0
            if a[0] == "move":
                _, i, j = a
                x_on.add((d, i, j, t))
                e -= c(i, j)
                pos[d] = j
                if j in risks_dict:
                    state[d] = "yeni_vardi"
                else:
                    state[d] = "ev"
            elif a[0] == "visit":
                visit_on.add((d, a[1], t))
                visited_now.add(a[1])
                e -= HOV
                state[d] = "ziyaret_etti"
            elif a[0] == "charge":
                chg_on.add((d, a[1], t))
                charge = CH
                last_charge[d] = t
            e_tmp = e + charge
            ovf = max(0.0, e_tmp - cfg.E_CAP)
            E[d] = e_tmp - ovf
            ovf_val[(d, t)] = ovf
            E_val[(d, t + 1)] = E[d]
            at_on.add((d, pos[d], t + 1))
        for i in hex_ids:
            slack_val[(i, t)] = max(0.0, tau[i] - max_interval[i])
            tau[i] = 0.0 if i in visited_now else tau[i] + cfg.DELTA_T
            tau_val[(i, t + 1)] = tau[i]

    # --- kendi kendine kontrol ---
    for d in DRONES:
        if pos[d] != home[d] or E[d] < target - 1e-6:
            return None
        if any(E_val[(d, t)] < cfg.E_MIN - 1e-6 for t in range(T_LEN + 1)):
            return None
    if any(v > 1500.0 for v in tau_val.values()):
        return None

    obj = (cfg.ALPHA * (sum(c(i, j) for (_, i, j, _) in x_on) + HOV * len(visit_on))
           + cfg.BETA * sum(risks_dict[i] * s for (i, _), s in slack_val.items())
           - cfg.GAMMA * sum(risks_dict[i] for (_, i, _) in visit_on)
           + 1e-4 * sum(tau_val.values()))
    return {"x": x_on, "at": at_on, "visit": visit_on, "charging": chg_on,
            "E": E_val, "overflow": ovf_val, "tau": tau_val, "slack": slack_val,
            "obj": obj}


# ==============================================================================
# TEK BLOK MILP
# ==============================================================================
def solve_block(cfg, V, hex_ids, stn_ids, DRONES, home,
                tau_step, travel_energy, allowed,
                start_loc, start_E, start_tau,
                risks_dict, max_interval,
                is_final_block, block_idx,
                no_fly=False, energy_scale=1.0,       # [V26]
                uc_hedef=None):                       # [V28] {hex: hedef dk} | None

    # [V27] Cozucu bagimsiz model. Asagidaki tum kisitlar V26 ile BIREBIR ayni;
    # yalnizca gp.quicksum -> S.quicksum, m.addConstr -> S.add degisti.
    S = SolverModel(cfg.SOLVER, f"Blok_{block_idx}", cfg)
    quicksum = S.quicksum

    T_LEN  = cfg.BLOCK_LEN
    T      = list(range(T_LEN))
    T_PLUS = list(range(T_LEN + 1))

    # -- [V26] UCUS DISI BLOK ------------------------------------------------
    # Ruzgar guvenlik esigi asildi: filo istasyonda kalir, yalnizca sarj olur.
    # [V27] V26'da UB sonradan 0'a cekiliyordu; burada degisken dogrudan ub=0
    # ile yaratiliyor. Matematiksel olarak ozdes.
    ub_move = 0 if no_fly else 1

    # -- Degiskenler ---------------------------------------------------------
    x = {(d, i, j, t): S.binary(f"x_{d}_{i}_{j}_{t}", ub=ub_move)
         for d in DRONES for (i, j) in allowed for t in T}

    at = {(d, i, t): S.binary(f"at_{d}_{i}_{t}")
          for d in DRONES for i in V for t in T_PLUS}

    visit = {(d, i, t): S.binary(f"visit_{d}_{i}_{t}", ub=ub_move)
             for d in DRONES for i in hex_ids for t in T}

    charging = {(d, s, t): S.binary(f"chg_{d}_{s}_{t}")
                for d in DRONES for s in stn_ids for t in T}

    E = {(d, t): S.cont(f"E_{d}_{t}", lb=cfg.E_MIN, ub=cfg.E_CAP)
         for d in DRONES for t in T_PLUS}

    overflow = {(d, t): S.cont(f"ovf_{d}_{t}", lb=0.0)
                for d in DRONES for t in T}

    tau = {(i, t): S.cont(f"tau_{i}_{t}", lb=0.0, ub=1500.0)
           for i in hex_ids for t in T_PLUS}

    slack = {(i, t): S.cont(f"slack_{i}_{t}", lb=0.0)
             for i in hex_ids for t in T}

    # -- BASLANGIC -----------------------------------------------------------
    for d in DRONES:
        for i in V:
            if i == start_loc[d]:
                S.add(at[d, i, 0] == 1, name=f"start_loc_{d}_{i}")
            else:
                S.add(at[d, i, 0] == 0, name=f"start_zero_{d}_{i}")
        S.add(E[d, 0] == start_E[d], name=f"start_E_{d}")

    for i in hex_ids:
        s_tau_clamped = min(start_tau.get(i, 0), 1400.0)
        S.add(tau[i, 0] == s_tau_clamped, name=f"tau_init_{i}")

    # -- AKIS / SUREKLILIK ---------------------------------------------------
    for d in DRONES:
        for t in T_PLUS:
            S.add(quicksum(at[d, i, t] for i in V) == 1,
                  name=f"tek_konum_{d}_{t}")

    for (d, i, j, t) in x:
        S.add(x[d, i, j, t] <= at[d, i, t], name=f"har_bas_{d}_{i}_{j}_{t}")

    for (d, i, j, t) in x:
        t_arr = t + tau_step[(i, j)]
        if t_arr <= T_LEN:
            S.add(at[d, j, t_arr] >= x[d, i, j, t],
                  name=f"varis_{d}_{i}_{j}_{t}")

    for d in DRONES:
        for i in V:
            for t in T:
                kalkis = quicksum(x[d, i, j, t] for j in V
                                  if j != i and (d, i, j, t) in x)
                S.add(at[d, i, t+1] + kalkis >= at[d, i, t],
                      name=f"yerinde_{d}_{i}_{t}")

    for d in DRONES:
        for t in T:
            exprs = [x[d, i, j, t] for (i, j) in allowed if (d, i, j, t) in x]
            if exprs:
                S.add(quicksum(exprs) <= 1, name=f"tek_har_{d}_{t}")

    # -- EYLEM TEKILLIGI -----------------------------------------------------
    for d in DRONES:
        for t in T:
            S.add(
                quicksum(x[d, i, j, t] for (i, j) in allowed
                         if (d, i, j, t) in x)
                + quicksum(visit[d, i, t] for i in hex_ids
                           if (d, i, t) in visit)
                + quicksum(charging[d, s, t] for s in stn_ids
                           if (d, s, t) in charging)
                <= 1,
                name=f"tek_eylem_{d}_{t}"
            )

    # -- ZIYARET -------------------------------------------------------------
    for (d, i, t) in visit:
        S.add(visit[d, i, t] <= at[d, i, t], name=f"vis_pos_{d}_{i}_{t}")

    # -- CARPISMA ------------------------------------------------------------
    for i in hex_ids:
        for t in T_PLUS:
            S.add(quicksum(at[d, i, t] for d in DRONES) <= 1,
                  name=f"carp_hex_{i}_{t}")

    seen_pairs = set()
    allowed_set = set(allowed)
    for (i, j) in allowed:
        if (j, i) in allowed_set and (j, i) not in seen_pairs:
            seen_pairs.add((i, j))
            for t in T:
                S.add(
                    quicksum(x[d, i, j, t] for d in DRONES
                             if (d, i, j, t) in x)
                    + quicksum(x[d, j, i, t] for d in DRONES
                               if (d, j, i, t) in x)
                    <= 1,
                    name=f"carp_kenar_{i}_{j}_{t}"
                )

    # -- PERIYODIK DENETIM ---------------------------------------------------
    # [V26] max_interval artik bu bloga ozel sozluktur. Kisit yapisi AYNI.
    BIG_M_TAU = 1500.0
    for i in hex_ids:
        for t in T:
            ziyaret = quicksum(visit[d, i, t] for d in DRONES
                               if (d, i, t) in visit)
            S.add(tau[i, t+1] <= BIG_M_TAU * (1 - ziyaret),
                  name=f"tau_reset_{i}_{t}")

    for i in hex_ids:
        for t in T:
            ziyaret = quicksum(visit[d, i, t] for d in DRONES
                               if (d, i, t) in visit)
            S.add(tau[i, t+1] >= tau[i, t] + cfg.DELTA_T - BIG_M_TAU * ziyaret,
                  name=f"tau_increase_{i}_{t}")

    for i in hex_ids:
        for t in T:
            S.add(tau[i, t] <= max_interval[i] + slack[i, t],
                  name=f"max_iv_{i}_{t}")

    # -- SARJ ----------------------------------------------------------------
    for (d, s, t) in charging:
        S.add(charging[d, s, t] <= at[d, s, t],
              name=f"sarj_konum_{d}_{s}_{t}")

    for s in stn_ids:
        for t in T:
            es_zamanli = quicksum(charging[d, s, t] for d in DRONES
                                  if (d, s, t) in charging)
            S.add(es_zamanli <= cfg.CAP_S, name=f"soket_{s}_{t}")

    for d in DRONES:
        for s in stn_ids:
            for j in V:
                if j != s:
                    for t in T:
                        if (d, s, j, t) in x:
                            S.add(cfg.E_DEP * x[d, s, j, t] <= E[d, t],
                                  name=f"dep_{d}_{s}_{j}_{t}")

    for s in stn_ids:
        for d1 in DRONES:
            for d2 in DRONES:
                if d1 == d2:
                    continue
                for t in T:
                    kalkis_d1 = quicksum(x[d1, s, j, t] for j in V
                                         if j != s and (d1, s, j, t) in x)
                    giris_d2 = quicksum(
                        charging[d2, s, tp]
                        for tp in range(t, min(t + cfg.S_WAIT + 1, T_LEN))
                        if (d2, s, tp) in charging
                    )
                    S.add(giris_d2 <= cfg.S_WAIT * (1 - kalkis_d1),
                          name=f"swait_{s}_{d1}_{d2}_{t}")

    # -- ENERJI --------------------------------------------------------------
    # [V26] Kenar enerjisi energy_scale ile carpilir (non-lineer ruzgar cezasi).
    hover_per_visit = cfg.D_HOVER * cfg.HOVER_TIME_MIN
    for d in DRONES:
        for t in T:
            ucus = quicksum(energy_scale * travel_energy[(i, j)] * x[d, i, j, t]
                            for (i, j) in allowed if (d, i, j, t) in x)
            hover = hover_per_visit * quicksum(
                visit[d, i, t] for i in hex_ids if (d, i, t) in visit)
            sarj = (cfg.C_RATE * cfg.DELTA_T) * quicksum(
                charging[d, s, t] for s in stn_ids if (d, s, t) in charging)
            S.add(E[d, t+1] == E[d, t] - ucus - hover + sarj - overflow[d, t],
                  name=f"enerji_{d}_{t}")
            S.add(overflow[d, t] <= sarj, name=f"ovf_ub_{d}_{t}")

    # -- CEVRIM KAPANISI -----------------------------------------------------
    for d in DRONES:
        S.add(at[d, home[d], T_LEN] == 1, name=f"end_home_{d}")
        if is_final_block:
            S.add(E[d, T_LEN] == cfg.E_CAP, name=f"cycle_close_E_{d}")
        else:
            S.add(E[d, T_LEN] >= cfg.E_BLOCK_END, name=f"end_energy_{d}")

    # -- AMAC FONKSIYONU -----------------------------------------------------
    toplam_enerji = (
        quicksum(energy_scale * travel_energy[(i, j)] * x[d, i, j, t]
                 for (d, i, j, t) in x)
        + hover_per_visit * quicksum(
            visit[d, i, t] for (d, i, t) in visit)
    )

    risk_ihlali = quicksum(
        risks_dict[i] * slack[i, t]
        for i in hex_ids for t in T
    )

    ilk_odul = {}                                                     # [V29]
    if getattr(cfg, "ZIYARET_ODULU", "her") == "ilk":
        ziyaret_by_hex = {i: [] for i in hex_ids}
        for (d, i, t) in visit:
            ziyaret_by_hex[i].append(visit[d, i, t])
        for i in hex_ids:
            if ziyaret_by_hex[i]:
                ilk_odul[i] = S.cont(f"ilk_ziyaret_{i}", lb=0.0, ub=1.0)
                S.add(ilk_odul[i] <= quicksum(ziyaret_by_hex[i]), name=f"ilk_ziyaret_{i}")
        ziyaret_odulu = quicksum(risks_dict[i] * ilk_odul[i] for i in ilk_odul)
    else:
        ziyaret_odulu = quicksum(
            risks_dict[i] * visit[d, i, t]
            for (d, i, t) in visit
        )
    EPSILON_TAU = 1e-4
    tau_toplam = quicksum(tau[i, t] for i in hex_ids for t in T_PLUS)

    # [V28] Uc maliyet: blok sonu tau'su sonraki ucusa acik blogun hedefini asmasin
    uc_asim = {}
    if uc_hedef:
        for i in hex_ids:
            uc_asim[i] = S.cont(f"uc_asim_{i}", lb=0.0)
            S.add(tau[i, T_LEN] <= uc_hedef[i] + uc_asim[i], name=f"uc_maliyet_{i}")
    uc_agirlik = float(getattr(cfg, "UC_AGIRLIK", 0.0))
    uc_terim = (quicksum(risks_dict[i] * uc_asim[i] for i in uc_asim)
                if uc_asim else 0.0)

    S.minimize(
        cfg.ALPHA * toplam_enerji
        + cfg.BETA  * risk_ihlali
        - cfg.GAMMA * ziyaret_odulu
        + EPSILON_TAU * tau_toplam
        + cfg.BETA * uc_agirlik * uc_terim
    )

    # -- [V27] SICAK BASLANGIC -----------------------------------------------
    warm_obj, warm_ok = None, None
    ws = getattr(cfg, "WARM_START", None)
    if ws is None:
        ws = True
    if getattr(cfg, "SADECE_KURAL", False):                     # [V29]
        ws = True
    if ws:
        g = greedy_start(cfg, V, hex_ids, stn_ids, DRONES, home, travel_energy,
                         allowed, start_loc, start_E, start_tau, risks_dict,
                         max_interval, is_final_block, no_fly, energy_scale,
                         prio=(getattr(cfg, "ONCELIK", None) or {}).get(block_idx))
        if g is None:
            warm_ok = False
        else:
            warm_obj = g["obj"]
            pairs = ([(x[k], 1.0) for k in g["x"]] + [(at[k], 1.0) for k in g["at"]]
                     + [(visit[k], 1.0) for k in g["visit"]]
                     + [(charging[k], 1.0) for k in g["charging"]]
                     + [(E[k], v) for k, v in g["E"].items()]
                     + [(overflow[k], v) for k, v in g["overflow"].items()]
                     + [(tau[k], v) for k, v in g["tau"].items()]
                     + [(slack[k], v) for k, v in g["slack"].items()])
            if uc_asim:                                             # [V28]
                g_asim = {i: max(0.0, g["tau"][(i, T_LEN)] - uc_hedef[i])
                          for i in hex_ids}
                pairs += [(uc_asim[i], v) for i, v in g_asim.items()]
                warm_obj += cfg.BETA * uc_agirlik * sum(
                    risks_dict[i] * v for i, v in g_asim.items())
            if ilk_odul:                                            # [V29]
                g_hex = {i for (d, i, t) in g["visit"]}
                pairs += [(ilk_odul[i], 1.0 if i in g_hex else 0.0) for i in ilk_odul]
                warm_obj += cfg.GAMMA * (
                    sum(risks_dict[i] for (d, i, t) in g["visit"])
                    - sum(risks_dict[i] for i in g_hex))
            warm_ok = S.set_start(pairs)

    # -- COZ -----------------------------------------------------------------
    S.optimize()

    status_text = S.status_text
    if S.n_sols == 0:
        if S.is_infeasible:
            try:
                ilp_path = os.path.join(cfg.OUTPUT_DIR,
                                        f"diag_v27_blok_{block_idx+1}_iis.ilp")
                lp_path = os.path.join(cfg.OUTPUT_DIR,
                                       f"diag_v27_blok_{block_idx+1}_full.lp")
                if not os.path.exists(lp_path):
                    print(f"\n  [DIAG] Blok {block_idx+1} INFEASIBLE - IIS hesaplaniyor...")
                    print(f"  [DIAG] no_fly={no_fly}, energy_scale={energy_scale:.3f}")
                    S.write(lp_path)
                    iis_names = S.iis_constraint_names(ilp_path)
                    print(f"  [DIAG] Yazildi: {os.path.basename(lp_path)} (+ IIS dosyasi)")
                    print(f"  [DIAG] IIS'te {len(iis_names)} cakisan kisit:")
                    from collections import Counter
                    kategori = Counter(n.split("_")[0] for n in iis_names)
                    for cat, sayi in kategori.most_common():
                        print(f"    {cat:25s}: {sayi}")
                    print(f"  [DIAG] Ilk 15 cakisan kisit:")
                    for n in iis_names[:15]:
                        print(f"    - {n}")
                    print(f"  [DIAG] Bu blok baslangic durumu:")
                    for d in DRONES:
                        print(f"    {d}: konum={start_loc[d]}, E={start_E[d]:.1f}%")
                    tau_max_5 = sorted(start_tau.items(), key=lambda x: -x[1])[:5]
                    print(f"  [DIAG] En yuksek 5 tau:")
                    for h, tv in tau_max_5:
                        print(f"    {h}: tau={tv:.1f} (max_iv={max_interval[h]:.0f})")
            except Exception as e:
                print(f"  [DIAG] IIS hesabi basarisiz: {e}")

        if status_text == "TIME_LIMIT":
            status_text = "TIME_LIMIT (cozum bulunamadi)"
        return {"failed": True,
                "status_code": status_text,
                "status_text": status_text,
                "runtime": S.runtime,
                "build_time": S.build_time}

    val = S.val

    # -- BITIS DURUMU --------------------------------------------------------
    end_loc = {}
    end_E   = {}
    for d in DRONES:
        for i in V:
            if val(at[d, i, T_LEN]) > 0.5:
                end_loc[d] = i
                break
        end_E[d] = val(E[d, T_LEN])

    end_tau = {i: val(tau[i, T_LEN]) for i in hex_ids}

    # -- OLAYLAR -------------------------------------------------------------
    hareketler = [(d, t, i, j) for (d, i, j, t), v in x.items()        if val(v) > 0.5]
    denetimler = [(d, t, i)    for (d, i, t),    v in visit.items()    if val(v) > 0.5]
    sarjlar    = [(d, t, s)    for (d, s, t),    v in charging.items() if val(v) > 0.5]
    enerji     = {d: [val(E[d, t]) for t in T_PLUS] for d in DRONES}

    slack_val = {(i, t): val(slack[i, t]) for i in hex_ids for t in T}
    toplam_slack = sum(slack_val.values())
    uc_asim_val = {i: val(v) for i, v in uc_asim.items()}               # [V28]
    risk_agirlikli_slack = sum(risks_dict[i] * sv for (i, t), sv in slack_val.items())
    if ilk_odul:                                                        # [V29]
        ziyaret_odulu_val = sum(risks_dict[i] for i in {i for (d, t, i) in denetimler})
    else:
        ziyaret_odulu_val = sum(risks_dict[i] for (d, t, i) in denetimler)

    # [V26] YENI: hex bazli GERCEK slack.
    slack_per_hex = {i: sum(slack_val[i, t] for t in T) for i in hex_ids}

    peak_per_station = {s: 0 for s in stn_ids}
    for t in T:
        for s in stn_ids:
            es_zamanli_t = sum(1 for (d, tt, ss) in sarjlar if tt == t and ss == s)
            peak_per_station[s] = max(peak_per_station[s], es_zamanli_t)

    return {
        "obj": S.obj,
        "gap": S.gap,                     # Gurobi tanimi (karsilastirilabilir)
        "gap_native": S.gap_native,       # [V27] cozucunun kendi tanimi
        "dual_bound": S.dual_bound,       # [V27]
        "runtime": S.runtime,
        "build_time": S.build_time,       # [V27] model kurulum suresi
        "status": status_text,
        "solver": cfg.SOLVER,             # [V27]
        "warm_obj": warm_obj,             # [V27] sicak baslangic amac degeri
        "warm_ok": warm_ok,               # [V27] cozucu kabul etti mi
        "end_loc": end_loc,
        "end_E": end_E,
        "end_tau": end_tau,
        "hareketler": hareketler,
        "denetimler": denetimler,
        "sarjlar": sarjlar,
        "enerji": enerji,
        "toplam_slack": toplam_slack,
        "risk_agirlikli_slack": risk_agirlikli_slack,
        "ziyaret_odulu": ziyaret_odulu_val,
        "uc_maliyet_aktif": bool(uc_asim),                                # [V28]
        "uc_asim_toplam_dk": sum(uc_asim_val.values()),
        "uc_asim_hex": sum(1 for v in uc_asim_val.values() if v > 1e-6),
        "uc_risk_asim": sum(risks_dict[i] * v for i, v in uc_asim_val.items()),
        "slack_per_hex": slack_per_hex,          # [V26]
        "peak_per_station": peak_per_station,
    }


# ==============================================================================
# CIKTI: CSV
# ==============================================================================
def export_csv(cfg, results, hex_ids, stn_ids, DRONES, risks,
               base_max_interval, MI):
    """Tum CSV ciktilarini yazar."""
    out = cfg.OUTPUT_DIR
    os.makedirs(out, exist_ok=True)

    rows = []
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        peaks = r["peak_per_station"]
        rows.append({
            "blok": b + 1,
            "saat_baslangic": b * cfg.BLOCK_HOURS,
            "saat_bitis":     (b + 1) * cfg.BLOCK_HOURS,
            "rejim":          r.get("rejim", "statik"),        # [V26]
            "ucus_yasak":     r.get("ucus_yasak", False),      # [V26]
            "enerji_carpan":  r.get("enerji_carpan", 1.0),     # [V26]
            "cozucu":         r.get("solver", "?"),                     # [V27]
            "durum":          r.get("status", "?"),                     # [V27]
            "obj":            r["obj"],
            "sicak_bas_obj":  r.get("warm_obj"),                        # [V27]
            "dual_bound":     r.get("dual_bound", float("nan")),        # [V27]
            "gap_pct":        r["gap"] * 100,
            "gap_native_pct": r.get("gap_native", float("nan")) * 100,  # [V27]
            "runtime_s":      r["runtime"],
            "kurulum_s":      r.get("build_time", float("nan")),        # [V27]
            "hareket_say":    len(r["hareketler"]),
            "denetim_say":    len(r["denetimler"]),
            "sarj_say":       len(r["sarjlar"]),
            "toplam_slack_dk":      r["toplam_slack"],
            "risk_agirlikli_slack": r["risk_agirlikli_slack"],
            "ziyaret_odulu":        r["ziyaret_odulu"],
            "uc_asim_toplam_dk":    r.get("uc_asim_toplam_dk", 0.0),   # [V28]
            "uc_asim_hex":          r.get("uc_asim_hex", 0),
            **{f"peak_{s}": peaks[s] for s in stn_ids},
        })
    pd.DataFrame(rows).to_csv(os.path.join(out, "blok_ozet.csv"),
                              index=False, encoding="utf-8")

    har_rows = []
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        for (d, t, i, j) in r["hareketler"]:
            har_rows.append({
                "dron": d, "blok": b + 1,
                "t_dilim_blok_ici": t,
                "t_dakika_global": b * cfg.BLOCK_HOURS * 60 + t * cfg.DELTA_T,
                "kaynak": i, "hedef": j,
            })
    # [V27] Satir yoksa bile basliklar yazilir (bos CSV okuyucuyu cokertiyordu)
    pd.DataFrame(har_rows, columns=["dron", "blok", "t_dilim_blok_ici",
                                    "t_dakika_global", "kaynak", "hedef"]
                 ).to_csv(os.path.join(out, "hareketler.csv"),
                                  index=False, encoding="utf-8")

    den_rows = []
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        for (d, t, i) in r["denetimler"]:
            den_rows.append({
                "dron": d, "blok": b + 1,
                "t_dilim_blok_ici": t,
                "t_dakika_global": b * cfg.BLOCK_HOURS * 60 + t * cfg.DELTA_T,
                "hex": i, "risk": risks[i],
                "max_interval_dk": MI[(i, b)],                 # [V26] bloga ozel
                "rejim": r.get("rejim", "statik"),             # [V26]
            })
    pd.DataFrame(den_rows, columns=["dron", "blok", "t_dilim_blok_ici",
                                    "t_dakika_global", "hex", "risk",
                                    "max_interval_dk", "rejim"]
                 ).to_csv(os.path.join(out, "denetimler.csv"),
                                  index=False, encoding="utf-8")

    srj_rows = []
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        for (d, t, s) in r["sarjlar"]:
            srj_rows.append({
                "dron": d, "blok": b + 1,
                "t_dilim_blok_ici": t,
                "t_dakika_global": b * cfg.BLOCK_HOURS * 60 + t * cfg.DELTA_T,
                "istasyon": s,
            })
    pd.DataFrame(srj_rows, columns=["dron", "blok", "t_dilim_blok_ici",
                                    "t_dakika_global", "istasyon"]
                 ).to_csv(os.path.join(out, "sarjlar.csv"),
                                  index=False, encoding="utf-8")

    # ---- Hex ozeti (GERCEK slack tabanli) ---------------------------------
    visit_per_hex = {h: 0 for h in hex_ids}
    slack_per_hex = {h: 0.0 for h in hex_ids}
    for r in results:
        if r is None:
            continue
        for (d, t, i) in r["denetimler"]:
            visit_per_hex[i] += 1
        for h, sv in r.get("slack_per_hex", {}).items():
            slack_per_hex[h] += sv

    n_slices = cfg.N_BLOCKS * cfg.BLOCK_LEN
    hex_rows = []
    for h in hex_ids:
        zs = visit_per_hex[h]
        ort_aralik = (cfg.TOTAL_HOURS * 60 / zs) if zs > 0 else float("inf")
        hex_rows.append({
            "hex": h,
            "risk": risks[h],
            "taban_max_interval_dk": base_max_interval[h],
            "min_max_interval_dk": min(MI[(h, b)] for b in range(cfg.N_BLOCKS)),
            "maks_max_interval_dk": max(MI[(h, b)] for b in range(cfg.N_BLOCKS)),
            "ziyaret_sayisi": zs,
            "ortalama_aralik_dk": ort_aralik if ort_aralik != float("inf") else "INF",
            # [V26] GERCEK metrikler
            "toplam_slack_dk": slack_per_hex[h],
            "ort_gecikme_dk_dilim": slack_per_hex[h] / n_slices,
            "ihlal": "VAR" if slack_per_hex[h] > 1e-6 else "YOK",
        })
    pd.DataFrame(hex_rows).to_csv(os.path.join(out, "hex_ziyaret_ozet.csv"),
                                  index=False, encoding="utf-8")

    sok_rows = []
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        for s in stn_ids:
            sok_rows.append({
                "blok": b + 1, "istasyon": s,
                "peak_blok_ici": r["peak_per_station"][s],
            })
    sok_df = pd.DataFrame(sok_rows)
    sok_df.to_csv(os.path.join(out, "soket_kullanim.csv"),
                  index=False, encoding="utf-8")
    if not sok_df.empty:
        global_peak = sok_df.groupby("istasyon")["peak_blok_ici"].max().to_dict()
    else:
        global_peak = {s: 0 for s in stn_ids}

    return visit_per_hex, slack_per_hex, global_peak


def export_block_details(cfg, results, hex_ids, DRONES):
    detay_dir = os.path.join(cfg.OUTPUT_DIR, "blok_detaylari")
    os.makedirs(detay_dir, exist_ok=True)
    for r in results:
        if r is None:
            continue
        b = r["block_idx"]
        en_rows = []
        for d in DRONES:
            for t, e_val in enumerate(r["enerji"][d]):
                en_rows.append({
                    "dron": d, "t_dilim": t,
                    "t_dakika": t * cfg.DELTA_T,
                    "enerji_pct": e_val,
                    "rejim": r.get("rejim", "statik"),
                })
        pd.DataFrame(en_rows).to_csv(
            os.path.join(detay_dir, f"blok_{b+1:02d}_enerji.csv"),
            index=False, encoding="utf-8"
        )


# ==============================================================================
# CIKTI: PNG
# ==============================================================================
def export_png_routes(cfg, results, coords, hex_ids, stn_ids, DRONES, risks):
    fig, ax = plt.subplots(figsize=(14, 11))

    risk_vals = [risks[h] for h in hex_ids]
    rmin, rmax = min(risk_vals), max(risk_vals)
    rspan = rmax - rmin if rmax > rmin else 1.0

    for h in hex_ids:
        x, y = coords[h]
        norm = (risks[h] - rmin) / rspan
        color = plt.cm.YlOrRd(0.3 + 0.6 * norm)
        ax.scatter(x, y, c=[color], s=180, alpha=0.7, edgecolors="gray",
                   linewidths=0.5, zorder=2)
        ax.annotate(h.replace("H", ""), (x, y), fontsize=5,
                    ha="center", va="center", zorder=3)

    for s in stn_ids:
        x, y = coords[s]
        ax.scatter(x, y, c="blue", s=400, marker="s", edgecolors="black",
                   linewidths=2, zorder=4)
        ax.annotate(s, (x, y), fontsize=12, fontweight="bold",
                    ha="center", va="center", color="white", zorder=5)

    cmap = plt.cm.tab10
    dron_colors = {d: cmap(i % 10) for i, d in enumerate(DRONES)}
    for d in DRONES:
        rota = []
        for r in results:
            if r is None:
                continue
            for (dd, t, i, j) in r["hareketler"]:
                if dd == d:
                    rota.append((i, j, r["block_idx"], t))
        for (i, j, b, t) in rota:
            xa, ya = coords[i]
            xb, yb = coords[j]
            ax.annotate("", xy=(xb, yb), xytext=(xa, ya),
                        arrowprops=dict(arrowstyle="->",
                                        color=dron_colors[d],
                                        alpha=0.45, lw=1.0),
                        zorder=1)

    legend_items = [
        Line2D([0], [0], marker="s", color="w", markerfacecolor="blue",
               markersize=12, label="Istasyon"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor=plt.cm.YlOrRd(0.9),
               markersize=10, label="Yuksek risk hex"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor=plt.cm.YlOrRd(0.3),
               markersize=10, label="Dusuk risk hex"),
    ]
    for d in DRONES:
        legend_items.append(
            Line2D([0], [0], color=dron_colors[d], lw=2, label=f"{d} rotasi")
        )
    ax.legend(handles=legend_items, loc="upper left", fontsize=10)

    baslik = f"Dron Rotalari - 24 Saatlik Plan ({cfg.N_BLOCKS} blok x {cfg.BLOCK_HOURS}h)"
    if cfg.WEATHER_ENABLED:
        baslik += f"\nHava: {cfg.WEATHER_ARKETIP if cfg.WEATHER_MODE=='sentetik' else cfg.WEATHER_DATE}"
    ax.set_title(baslik, fontsize=13)
    ax.set_xlabel("Dogu (m)")
    ax.set_ylabel("Kuzey (m)")
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.3)

    out_path = os.path.join(cfg.OUTPUT_DIR, "dron_rotalari.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_path


def export_png_energy(cfg, results, DRONES, NOFLY=None):
    fig, ax = plt.subplots(figsize=(14, 6))

    cmap = plt.cm.tab10
    dron_colors = {d: cmap(i % 10) for i, d in enumerate(DRONES)}
    for d in DRONES:
        zincir = []
        for r in results:
            if r is None:
                continue
            b = r["block_idx"]
            offset_min = b * cfg.BLOCK_HOURS * 60
            for t, e_val in enumerate(r["enerji"][d]):
                if t == 0 and b > 0:
                    continue
                zincir.append((offset_min + t * cfg.DELTA_T, e_val))
        if zincir:
            xs = [p[0] / 60 for p in zincir]
            ys = [p[1] for p in zincir]
            ax.plot(xs, ys, label=d, color=dron_colors[d],
                    lw=1.8, marker="o", markersize=2)

    # [V26] Ucus disi bloklari gri bantla isaretle
    if NOFLY:
        etiketlendi = False
        for b, yasak in NOFLY.items():
            if yasak:
                ax.axvspan(b * cfg.BLOCK_HOURS, (b + 1) * cfg.BLOCK_HOURS,
                           color="gray", alpha=0.25,
                           label=None if etiketlendi else "Ucus disi (ruzgar)")
                etiketlendi = True

    ax.axhline(y=cfg.E_MIN, color="red", linestyle="--", alpha=0.4,
               label=f"E_MIN ({cfg.E_MIN}%)")
    ax.axhline(y=cfg.E_DEP, color="orange", linestyle="--", alpha=0.4,
               label=f"E_DEP ({cfg.E_DEP}%)")

    for b in range(1, cfg.N_BLOCKS):
        ax.axvline(x=b * cfg.BLOCK_HOURS, color="gray",
                   linestyle=":", alpha=0.3)

    ax.set_title("Dron Enerji Profili - 24 Saat", fontsize=14)
    ax.set_xlabel("Saat")
    ax.set_ylabel("Enerji (%)")
    ax.set_xlim(0, cfg.TOTAL_HOURS)
    ax.set_ylim(0, 105)
    ax.legend(loc="lower left", fontsize=9)
    ax.grid(True, alpha=0.3)

    out_path = os.path.join(cfg.OUTPUT_DIR, "enerji_profili.png")
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ==============================================================================
# ANA ROLLING HORIZON DONGUSU
# ==============================================================================
# ==============================================================================
# [V27] ABLASYON KOLU YARDIMCILARI
# ==============================================================================
def apply_kol(cfg):
    """cfg.KOL'a gore hava ayarlarini yazar."""
    kol = (cfg.KOL or "").upper()
    if not kol:
        return cfg
    if kol == "A":
        cfg.WEATHER_ENABLED = False
        cfg.ENERGY_KAPPA = 0.0
    elif kol == "B":
        cfg.WEATHER_ENABLED = True
        cfg.ENERGY_KAPPA = 0.0
    elif kol == "C":
        cfg.WEATHER_ENABLED = True
        cfg.ENERGY_KAPPA = cfg.KAPPA_KOL_C
    else:
        raise ValueError(f"Bilinmeyen KOL: {cfg.KOL!r} ('A' | 'B' | 'C')")
    return cfg


def uc_maliyet_hedefi(cfg, MI, NOFLY, hex_ids, b):
    """[V28] Blok b sonu icin hedef tau {hex: dk} ya da None (uc maliyet yok)."""
    n = cfg.N_BLOCKS
    if not getattr(cfg, "UC_MALIYET", False) or b >= n - 1 or NOFLY.get(b, False):
        return None
    sonraki, ara = b + 1, 0
    while sonraki < n and NOFLY.get(sonraki, False):
        ara += 1
        sonraki += 1
    if sonraki >= n:                  # gunde ucusa acik blok kalmadi
        return None
    mi_s = wx.max_interval_for_block(MI, hex_ids, sonraki)
    blok_dk = cfg.BLOCK_LEN * cfg.DELTA_T
    return {i: max(0.0, mi_s[i] - ara * blok_dk) for i in hex_ids}


def kol_etiketi(cfg):
    """Cikti alt klasoru: kolA | kolB_<gun> | kolC_<gun>[_k0.5]."""
    uc = (f"_uc{float(cfg.UC_AGIRLIK):g}"                    # [V28]
          if getattr(cfg, "UC_MALIYET", False) else "")
    if getattr(cfg, "ZIYARET_ODULU", "her") == "ilk":           # [V29]
        uc += "_ilk"
    if getattr(cfg, "ONCELIK", None):                           # [V29] ALNS
        uc += "_alns"
    elif getattr(cfg, "SADECE_KURAL", False):                   # [V29]
        uc += "_kural"
    n_std = len(PA.DRONES_HOME.get(HEX_SCALE, PA.DRONES_HOME["44"]))
    if len(cfg.DRONES_HOME) != n_std:                        # [V28] filo duyarliligi
        uc += f"_d{len(cfg.DRONES_HOME)}"
    if not cfg.WEATHER_ENABLED:
        return "kolA" + uc
    kol = "C" if cfg.ENERGY_KAPPA > 0 else "B"
    gun = cfg.WEATHER_ARKETIP if cfg.WEATHER_MODE == "sentetik" else cfg.WEATHER_DATE
    etiket = f"kol{kol}_{gun}"
    if kol == "C" and abs(cfg.ENERGY_KAPPA - 0.8) > 1e-9:
        etiket += f"_k{cfg.ENERGY_KAPPA:g}"
    w = getattr(cfg, "W_NOFLY", None)                        # [V27] duyarlilik
    if w is not None and abs(float(w) - wx.WeatherConfig.W_NOFLY) > 1e-9:
        etiket += f"_w{float(w):g}"
    if getattr(cfg, "REJIM_ADI", None):                      # [V29] duyarlilik
        etiket += f"_r{cfg.REJIM_ADI}"
    return etiket + uc


def main(cfg=None):
    """[V27] cfg verilirse onu kullanir (V25 zone runner boyle cagirir)."""
    cfg = cfg or Config()
    apply_kol(cfg)
    cfg.ETIKET = kol_etiketi(cfg)
    # OUTPUT_DIR_SABIT=True ise cagiran (V25) klasoru kendisi belirlemistir.
    if not getattr(cfg, "OUTPUT_DIR_SABIT", False):
        cfg.OUTPUT_DIR = os.path.join(cfg.OUTPUT_DIR, cfg.ETIKET)

    print("=" * 78)
    print(" DRON ERKEN YANGIN TESPIT - V29 (GUROBI)")
    print(f" {cfg.TOTAL_HOURS}h plan = {cfg.N_BLOCKS} blok x {cfg.BLOCK_HOURS}h "
          f"| Kayan Ufuk | Olcek: {cfg.SCALE_NAME} hex")
    print("=" * 78)

    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)

    # ---- Veri -------------------------------------------------------------
    coords, risks, hex_ids, stn_ids, lat_ref, lon_ref, m_per_lon = load_data(cfg)
    V      = hex_ids + stn_ids
    DRONES = list(cfg.DRONES_HOME.keys())
    home   = cfg.DRONES_HOME

    tau_step, travel_energy = compute_geometry(coords, V, cfg)
    allowed = range_filter(V, travel_energy, hex_ids, stn_ids, cfg)

    base_max_interval, risk_min, risk_max = compute_max_interval(risks, hex_ids, cfg)

    # ---- [V26] Hava profili ------------------------------------------------
    MI, REG, NOFLY, SCALE, hava_etiketi = setup_weather(
        cfg, hex_ids, base_max_interval)

    # ---- Bilgi -------------------------------------------------------------
    print(f"\n[Konfigurasyon]")
    print(f"  Hex sayisi   : {len(hex_ids)}")
    print(f"  Istasyon     : {len(stn_ids)} ({', '.join(stn_ids)})")
    print(f"  Dron         : {len(DRONES)} ({', '.join(DRONES)})")
    print(f"  Blok         : {cfg.N_BLOCKS} adet x {cfg.BLOCK_LEN} dilim")
    print(f"  Risk araligi : {risk_min:.2f} - {risk_max:.2f}")
    print(f"  Izinli kenar : {len(allowed)}")

    print(f"\n[V26 Hava Rejimi]")
    print(f"  Kol / etiket    : {cfg.KOL} / {cfg.ETIKET}")
    print(f"  Kaynak          : {hava_etiketi}")
    print(f"  ENERGY_KAPPA    : {cfg.ENERGY_KAPPA}")
    print(f"  Ucus disi blok  : {sum(1 for b in NOFLY if NOFLY[b])}/{cfg.N_BLOCKS}")
    print(f"  Taban maxint    : {min(base_max_interval.values()):.0f} - "
          f"{max(base_max_interval.values()):.0f} dk")
    print(f"  Dinamik maxint  : {min(MI.values()):.0f} - {max(MI.values()):.0f} dk")

    print(f"\n[Amac Fonksiyonu]")
    print(f"  min  {cfg.ALPHA}*enerji + {cfg.BETA}*risk*slack - {cfg.GAMMA}*risk*visit")
    if getattr(cfg, "UC_MALIYET", False):
        print(f"       + {cfg.BETA}*{cfg.UC_AGIRLIK:g}*risk*uc_asim   [V28 uc maliyet]")
    if getattr(cfg, "ZIYARET_ODULU", "her") == "ilk":
        print("       (ziyaret odulu: her hucrenin blok icindeki ILK ziyareti -- V29)")

    print(f"\n[Cozucu]  {cfg.SOLVER.upper()}")
    print(f"  Limit/blok: {cfg.TIME_LIMIT_PER_BLOCK}s, MIP gap: %{cfg.MIP_GAP*100:.0f} "
          f"(tanim: {cfg.GAP_DEFINITION})")

    # ---- Baslangic durumu --------------------------------------------------
    current_loc = {d: home[d] for d in DRONES}
    current_E   = {d: cfg.E_CAP for d in DRONES}
    current_tau = {i: 0.0 for i in hex_ids}

    total_results = []
    total_start = timer.time()
    recovery_count = 0
    recovery_blocks = []

    print(f"\n{'-' * 78}")
    print(f" {'Blok':>5} {'Saat':>12} {'Rejim':>10} {'Obj':>10} {'Gap':>7} {'Sure':>7}")
    print(f"{'-' * 78}")

    for b in range(cfg.N_BLOCKS):
        is_final = (b == cfg.N_BLOCKS - 1)
        saat_s   = b * cfg.BLOCK_HOURS
        saat_e   = (b + 1) * cfg.BLOCK_HOURS

        # [V26] Bloga ozel parametreler
        mi_b = wx.max_interval_for_block(MI, hex_ids, b)
        uc_hedef = uc_maliyet_hedefi(cfg, MI, NOFLY, hex_ids, b)     # [V28]

        try:
            result = solve_block(
                cfg, V, hex_ids, stn_ids, DRONES, home,
                tau_step, travel_energy, allowed,
                current_loc, current_E, current_tau,
                risks, mi_b,
                is_final, b,
                no_fly=NOFLY[b], energy_scale=SCALE[b],
                uc_hedef=uc_hedef
            )
        except SolverError as e:
            # [V27] Lisans/kurulum hatasi: diger bloklar da ayni hatayi verir.
            print(f"\n  [COZUCU HATASI] Blok {b+1}: {e}")
            print(f"  Kosum durduruldu; kalan {cfg.N_BLOCKS - b - 1} blok denenmedi.")
            break
        except Exception as e:
            # [V27] Beklenmeyen hata (kod hatasi vb.) da tum bloklarda tekrar
            # edecegi icin kosum durdurulur; iz (traceback) yazdirilir.
            import traceback
            print(f"\n  [HATA] Blok {b+1}: {type(e).__name__}: {e}")
            traceback.print_exc()
            print(f"  Kosum durduruldu; kalan {cfg.N_BLOCKS - b - 1} blok denenmedi.")
            break

        if result is None or result.get("failed", False):
            if result and result.get("failed"):
                status_text = result.get("status_text", "?")
                rt = result.get("runtime", 0)
                print(f"  {b+1:>3}/{cfg.N_BLOCKS:<2} {saat_s:>2}:00-{saat_e:>2}:00"
                      f" {REG[b]:>10}   COZUMSUZ [{status_text}] ({rt:.1f}s)")
            else:
                print(f"  {b+1:>3}/{cfg.N_BLOCKS:<2} {saat_s:>2}:00-{saat_e:>2}:00"
                      f" {REG[b]:>10}   HATA - blok atlandi")

            recovery_count += 1
            recovery_blocks.append(b + 1)
            current_loc = {d: home[d] for d in DRONES}
            current_E   = {d: cfg.E_CAP for d in DRONES}
            current_tau = {
                i: min(current_tau[i] + cfg.BLOCK_LEN * cfg.DELTA_T, 1400.0)
                for i in current_tau
            }
            continue

        current_loc = result["end_loc"]
        current_E   = result["end_E"]
        current_tau = {i: min(result["end_tau"][i], 1400.0)
                       for i in result["end_tau"]}

        nofly_isaret = "  [UCUS DISI]" if NOFLY[b] else ""
        print(f"  {b+1:>3}/{cfg.N_BLOCKS:<2} "
              f"{saat_s:>2}:00-{saat_e:>2}:00 "
              f"{REG[b]:>10} "
              f"{result['obj']:>9.2f} "
              f"{result['gap']*100:>5.1f}% "
              f"{result['runtime']:>5.1f}s{nofly_isaret}")

        result["block_idx"]     = b
        result["rejim"]         = REG[b]      # [V26]
        result["ucus_yasak"]    = NOFLY[b]    # [V26]
        result["enerji_carpan"] = SCALE[b]    # [V26]
        total_results.append(result)

    total_runtime = timer.time() - total_start

    # ==========================================================================
    # KONSOLIDE RAPOR
    # ==========================================================================
    print(f"\n{'=' * 78}")
    print(" 24 SAATLIK PLAN OZETI")
    print(f"{'=' * 78}")

    if not total_results:
        print("  Hicbir blok cozulmedi. Konfigurasyonu gozden gecirin.")
        return None

    toplam_obj  = sum(r["obj"]                  for r in total_results)
    toplam_har  = sum(len(r["hareketler"])      for r in total_results)
    toplam_den  = sum(len(r["denetimler"])      for r in total_results)
    toplam_srj  = sum(len(r["sarjlar"])         for r in total_results)
    toplam_slk  = sum(r["toplam_slack"]         for r in total_results)
    toplam_rsl  = sum(r["risk_agirlikli_slack"] for r in total_results)
    toplam_zod  = sum(r["ziyaret_odulu"]        for r in total_results)

    visited_unique = set()
    visit_per_hex  = {h: 0 for h in hex_ids}
    slack_per_hex  = {h: 0.0 for h in hex_ids}
    for r in total_results:
        for (d, t, i) in r["denetimler"]:
            visited_unique.add(i)
            visit_per_hex[i] += 1
        for h, sv in r.get("slack_per_hex", {}).items():
            slack_per_hex[h] += sv

    global_peak = {s: 0 for s in stn_ids}
    for r in total_results:
        for s in stn_ids:
            global_peak[s] = max(global_peak[s], r["peak_per_station"][s])

    # [V26] GERCEK ihlal: tau profiline dayali
    ihlal_gercek = [h for h in hex_ids if slack_per_hex[h] > 1e-6]
    n_slices = cfg.N_BLOCKS * cfg.BLOCK_LEN
    ort_gecikme = toplam_slk / (len(hex_ids) * n_slices)

    print(f"  Toplam obj         : {toplam_obj:.2f}")
    print(f"  Toplam hareket     : {toplam_har}")
    print(f"  Toplam denetim     : {toplam_den}")
    print(f"  Toplam sarj olayi  : {toplam_srj}")
    print(f"  Benzersiz hex      : {len(visited_unique)}/{len(hex_ids)} "
          f"(%{100*len(visited_unique)/len(hex_ids):.1f})")
    print(f"  Toplam sure        : {total_runtime:.1f} s ({total_runtime/60:.1f} dk)")

    print(f"\n  [V26] GECIKME METRIKLERI (tau profiline dayali)")
    print(f"  Toplam slack       : {toplam_slk:,.1f} dk (ham, birikimli)")
    print(f"  Ort. gecikme       : {ort_gecikme:.2f} dk / hex / dilim  <-- RAPORDA BUNU KULLANIN")
    print(f"  Risk-agir. slack   : {toplam_rsl:,.2f}")
    print(f"  Ihlal eden hex     : {len(ihlal_gercek)}/{len(hex_ids)} "
          f"(%{100*len(ihlal_gercek)/len(hex_ids):.1f})")
    print(f"  Ziyaret odulu top. : {toplam_zod:.2f}")

    if recovery_count == 0:
        print(f"\n  Recovery tetigi    : 0 (tum bloklar feasible) [OK]")
    else:
        print(f"\n  Recovery tetigi    : {recovery_count}/{cfg.N_BLOCKS} blok COZUMSUZ")
        print(f"    Cozumsuz bloklar : {recovery_blocks}")
        print(f"    UYARI: Recovery palyatifi modeli kandiriyor (isinlama).")
        print(f"           Raporda 'X blok cozulemedi' olarak belirtilmeli.")

    # [V26] Rejim bazli kirilim
    print(f"\n  Rejim bazli kirilim:")
    print(f"    {'Rejim':>10} {'Blok':>6} {'Denetim':>9} {'Slack(dk)':>12} {'E.carpan':>9}")
    rejimler = {}
    for r in total_results:
        rj = r.get("rejim", "statik")
        if rj not in rejimler:
            rejimler[rj] = {"n": 0, "den": 0, "slk": 0.0, "sc": []}
        rejimler[rj]["n"] += 1
        rejimler[rj]["den"] += len(r["denetimler"])
        rejimler[rj]["slk"] += r["toplam_slack"]
        rejimler[rj]["sc"].append(r.get("enerji_carpan", 1.0))
    for rj, v in rejimler.items():
        sc_ort = sum(v["sc"]) / len(v["sc"])
        print(f"    {rj:>10} {v['n']:>6} {v['den']:>9} {v['slk']:>12,.0f} {sc_ort:>9.3f}")

    print(f"\n  Hex bazli ziyaret dagilimi:")
    if visit_per_hex:
        zs_vals = sorted(visit_per_hex.values())
        print(f"    Min / Med / Max : {min(zs_vals)} / "
              f"{zs_vals[len(zs_vals)//2]} / {max(zs_vals)}")
        en_cok = max(visit_per_hex, key=visit_per_hex.get)
        en_az  = min(visit_per_hex, key=visit_per_hex.get)
        print(f"    En cok: {en_cok} ({visit_per_hex[en_cok]} kez, R={risks[en_cok]:.2f})")
        print(f"    En az : {en_az} ({visit_per_hex[en_az]} kez, R={risks[en_az]:.2f})")

    if ihlal_gercek:
        print(f"\n  En cok gecikme yasayan 5 hex:")
        en_kotu = sorted(ihlal_gercek, key=lambda h: -slack_per_hex[h])[:5]
        for h in en_kotu:
            print(f"    {h}: slack={slack_per_hex[h]:>9,.0f} dk, "
                  f"R={risks[h]:.2f}, ziyaret={visit_per_hex[h]}, "
                  f"taban_maxint={base_max_interval[h]:.0f} dk")

    print(f"\n  Istasyon pik kullanim (CAP_S={cfg.CAP_S}):")
    for s in stn_ids:
        print(f"    {s}: global pik = {global_peak[s]:.0f} -> "
              f"onerilen soket: {int(global_peak[s] + 1)}")

    # ==========================================================================
    # CIKTI DOSYALARI
    # ==========================================================================
    print(f"\n{'=' * 78}")
    print(" CIKTI DOSYALARI")
    print(f"{'=' * 78}")

    if cfg.EXPORT_CSV:
        export_csv(cfg, total_results, hex_ids, stn_ids, DRONES,
                   risks, base_max_interval, MI)
        print(f"  [CSV] blok_ozet.csv, hareketler.csv, denetimler.csv,")
        print(f"        sarjlar.csv, hex_ziyaret_ozet.csv, soket_kullanim.csv")
        if cfg.WEATHER_ENABLED:
            print(f"  [CSV] hava_rejimi.csv")

    if cfg.EXPORT_BLOCK_DETAILS:
        export_block_details(cfg, total_results, hex_ids, DRONES)
        print(f"  [DETAY] blok_detaylari/blok_NN_enerji.csv")

    if cfg.EXPORT_PNG:
        try:
            export_png_routes(cfg, total_results, coords, hex_ids,
                              stn_ids, DRONES, risks)
            print(f"  [PNG] dron_rotalari.png")
        except Exception as e:
            print(f"  [PNG] dron_rotalari.png HATASI: {e}")
        try:
            export_png_energy(cfg, total_results, DRONES, NOFLY)
            print(f"  [PNG] enerji_profili.png")
        except Exception as e:
            print(f"  [PNG] enerji_profili.png HATASI: {e}")

    print(f"\n  Cikti dizini: {cfg.OUTPUT_DIR}")
    print(f"{'=' * 78}\n")
    return cfg.OUTPUT_DIR


if __name__ == "__main__":
    main()
