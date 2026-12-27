# -*- coding: utf-8 -*-
"""
================================================================================
WEATHER.PY  (v2)  --  Hava -> Dinamik Ziyaret Araligi, Ucus Yasagi, Enerji
================================================================================
Ana koda (ktsdp_v27.py) blok bazli UC bilgi uretir:
  1) MI    : her hucrenin her bloktaki ziyaret araligi (yangin tehlikesine gore)
  2) NOFLY : blokta ucus yasagi var mi (dron guvenligine gore)
  3) SCALE : blokta ucus enerjisi carpani (ruzgara gore, non-lineer)

Matematiksel yapi DEGISMEZ (hepsi parametre, karar degiskeni degil):
  tau[i,t] <= max_interval[i][b] + slack[i,t]   -> dogrusal kalir.

--------------------------------------------------------------------------------
v2 DEGISIKLIKLERI (v1'e gore)
--------------------------------------------------------------------------------
 1. Yangin tehlikesi ile ucus guvenligi AYRILDI.
    v1'de ikisi de ruzgara bagliydi; ortalama ruzgar > 10 ise maks ruzgar da
    > 10 oldugundan kritik rejime ruzgarla HIC girilemiyordu (mantik hatasi).
      Tehlike  -> Kanada Yangin Hava Indeksi (FWI), blok bazli   (fwi.py)
      Guvenlik -> 100 m ruzgari > W_NOFLY ise ucus yok
 2. Rejim esikleri ham T/RH/ruzgar yerine FWI siniflari:
      "yerel" : Seferihisar'in kendi FWI dagiliminin yuzdelikleri
                (hava_hazirla.py uretir -> fwi_esikleri_seferihisar.csv)
      "effis" : EFFIS Avrupa siniflari (karsilastirma / yedek)
 3. Enerji modeli: Zeng, Xu & Zhang (2019) doner kanat guc modeli, DJI M30T
    uretici verisine kalibre ("zeng_m30t"). Eski KAPPA modeli duyarlilik
    analizi icin korundu ("kappa").
 4. Rejim etkisi tek basina kapatilabilir (REJIM_ENABLED) -> Kol D.
 5. Open-Meteo'dan 10 m ruzgar da cekilir (FWI 10 m ruzgarla tanimli).
 6. Yanlis atiflar duzeltildi: "Ito vd. 2022" (bulunamadi) -> Zeng vd. 2019;
    Abujayyab vd. 2022 (mekansal calisma, esik vermez) kaldirildi.
 7. [v2.1] Yerel esik dosyasi yoksa EFFIS'e sessizce gecmek yerine durur;
    veri bosluklari 0 ile doldurulmaz; gecmis yanginlarla esik dogrulamasi
    (fire_validation, hava_hazirla.py --yangin). Saatlik FFMC yagis
    duzeltmesi fwi.py'de.

--------------------------------------------------------------------------------
REJIMLER
--------------------------------------------------------------------------------
  dusuk     : FWI < p50            -> k=1.6  (seyrek denetim)
  normal    : p50 <= FWI < p75     -> k=1.0  (tez ayari)
  yuksek    : p75 <= FWI < p90     -> k=0.7
  kritik    : FWI >= p90           -> k=0.5
  ucus_disi : W100_max > 10 m/s    -> filo yerde; tehlike sinifi ayrica
                                      'tehlike' sutununda saklanir
  k carpanlari literatur karsiligi olmayan senaryo parametreleridir;
  duyarlilik analiziyle raporlanmalidir.
================================================================================
"""

import math
import os

import numpy as np
import pandas as pd

import fwi as _fwi

_HERE = os.path.dirname(os.path.abspath(__file__))


# ==============================================================================
# YAPILANDIRMA
# ==============================================================================
class WeatherConfig:
    """Tum hava ayarlari burada."""

    # ---- Pilot bolge (Seferihisar - Teos OKA merkezi) ----------------------
    LAT = 38.1840
    LON = 26.7850

    # ---- Blok yapisi -------------------------------------------------------
    BLOCK_HOURS = 2
    N_BLOCKS = 12

    # ---- Ucus guvenligi (DJI Matrice 30T) ----------------------------------
    # Uretici: maks. ruzgar dayanimi 12 m/s (kalkis/inis). 2 m/s guvenlik payi;
    # saatlik ortalama veri ani hamleleri gostermedigi icin pay gereklidir.
    W_MAX_SPEC = 12.0
    W_NOFLY = 10.0         # m/s, 100 m ruzgarinin blok icindeki maksimumu

    # ---- Rejim (yangin tehlikesi) ------------------------------------------
    REJIM_ENABLED = True            # False -> tum bloklar k=1, ucus yasagi yok (Kol D)
    FWI_ESIK_KAYNAGI = "yerel"      # "yerel" | "effis"
    FWI_ESIK_DOSYASI = os.path.join(_HERE, "fwi_esikleri_seferihisar.csv")
    # EFFIS siniflari (Copernicus CEMS): <5.2 cok dusuk, 5.2-11.2 dusuk,
    # 11.2-21.3 orta, 21.3-38 yuksek, 38-50 cok yuksek, >=50 asiri.
    # 4 rejime eslem: (cok dusuk+dusuk) | orta | yuksek | (cok yuksek+asiri)
    EFFIS_ESIKLERI = (11.2, 21.3, 38.0)
    # Gunluk FWI kodlarinin hesaplandigi yerel saat (standart: oglen)
    FWI_OGLEN_SAATI = 12
    # Gercek veride hedef gunden once en az bu kadar gun olmali (kod hafizasi)
    FWI_MIN_ISINMA_GUN = 60

    K = {
        "dusuk":     1.6,
        "normal":    1.0,
        "yuksek":    0.7,
        "kritik":    0.5,
        "ucus_disi": 1.0,   # ucus yok; carpan anlamsiz
        "statik":    1.0,   # REJIM_ENABLED=False
    }

    # ---- Guvenlik tabani ---------------------------------------------------
    MAXINT_FLOOR = 120.0   # dk; ucus+tarama+donus+sarj cevrimi bunun altina inemez

    # ---- Enerji ------------------------------------------------------------
    # "otomatik"  : ktsdp_v27 ile uyum icin. ENERGY_KAPPA == 0 -> "kapali"
    #               (Kol B), ENERGY_KAPPA > 0 -> "zeng_m30t" (Kol C).
    #               Yani ktsdp_v27 degismeden Kol C artik Zeng modelini kullanir.
    # "zeng_m30t" : Zeng vd. (2019) Denk. 6, M30T'ye kalibre
    # "kappa"     : P = 1 + KAPPA (v_a/V)^3  sadelestirilmis model (duyarlilik)
    # "kapali"    : carpan = 1
    ENERGY_MODEL = "otomatik"
    ENERGY_KAPPA = 0.0
    V_CRUISE = 15.0
    N_DIR_SAMPLES = 72
    ENERGY_SCALE_CAP = 3.0

    REGIME_ORDER = ["dusuk", "normal", "yuksek", "kritik", "ucus_disi"]


# ==============================================================================
# 1) VERI KAYNAGI
# ==============================================================================
OPENMETEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
# 10 m -> 100 m donusumu yalnizca 10 m verisi OLMAYAN eski CSV'ler ve sentetik
# gunler icin (kuvvet yasasi, alfa = 1/7, notr kararlilik). Gercek veride
# Open-Meteo'nun 10 m degeri kullanilir.
_W10_ORANI = (10.0 / 100.0) ** (1.0 / 7.0)     # ~0.72


def fetch_openmeteo(lat, lon, start_date, end_date, timezone="Europe/Istanbul"):
    """
    Open-Meteo Historical Weather API (ERA5) saatlik veri. Internet gerekir.

        df = fetch_openmeteo(38.184, 26.785, "2015-01-01", "2025-12-31")
        df.to_csv("seferihisar_hava.csv", index=False)

    Sutunlar: time, T (degC), RH (%), W (m/s, 100 m), W10 (m/s, 10 m),
              WDIR (deg, 100 m), PRCP (mm/saat)
    """
    import json
    import urllib.parse
    import urllib.request

    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start_date, "end_date": end_date,
        "hourly": ",".join([
            "temperature_2m", "relative_humidity_2m",
            "wind_speed_100m", "wind_direction_100m",
            "wind_speed_10m", "precipitation",
        ]),
        "wind_speed_unit": "ms",
        "timezone": timezone,
    }
    url = OPENMETEO_ARCHIVE + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=180) as resp:
        h = json.loads(resp.read().decode("utf-8"))["hourly"]
    return pd.DataFrame({
        "time": pd.to_datetime(h["time"]),
        "T": h["temperature_2m"],
        "RH": h["relative_humidity_2m"],
        "W": h["wind_speed_100m"],
        "W10": h["wind_speed_10m"],
        "WDIR": h["wind_direction_100m"],
        "PRCP": h["precipitation"],
    })


def load_hourly_csv(path):
    """fetch_openmeteo ciktisi CSV'yi okur."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Hava verisi yok: {path}\n"
                                f"  Once:  python hava_hazirla.py")
    df = pd.read_csv(path)
    df.columns = df.columns.str.strip().str.replace("﻿", "")
    df["time"] = pd.to_datetime(df["time"])
    if "W10" not in df.columns:
        print("  [UYARI] CSV'de 10 m ruzgar (W10) yok; 100 m'den kuvvet yasasiyla "
              "turetiliyor. hava_hazirla.py ile veriyi yeniden indirin.")
        df["W10"] = df["W"] * _W10_ORANI
    # [DUZELTME] Eskiden tum sutunlarda kalan bosluklar 0 ile doluyordu
    # (T=0 degC, RH=%0 -> sahte asiri kuruluk). Simdi: kisa bosluklar (<=3 saat)
    # dogrusal doldurulur, yagis 0 kabul edilir, uzun bosluk hata verir.
    df = df.sort_values("time").reset_index(drop=True)
    df["PRCP"] = df["PRCP"].astype(float).fillna(0.0)
    for c in ("T", "RH", "W", "W10"):
        df[c] = df[c].astype(float).interpolate(limit=3, limit_direction="both")
    eksik = df[["T", "RH", "W", "W10"]].isna().any(axis=1)
    if eksik.any():
        raise ValueError(f"{path}: {int(eksik.sum())} saatte 3 saatten uzun veri "
                         f"boslugu var (ilk: {df.loc[eksik, 'time'].iloc[0]}). "
                         f"Veriyi yeniden indirin: python hava_hazirla.py --yeniden")
    df["RH"] = df["RH"].clip(0.0, 100.0)
    return df


# ==============================================================================
# 2) SENTETIK ARKETIP GUNLER  (YALNIZ KOD TESTI -- raporda kullanilmaz)
# ==============================================================================
# FWI hafizali bir indekstir; tek gunluk sentetik seri icin onceki gunlerin
# kuruluk durumu (FFMC0, DMC0, DC0) VARSAYILIR. Bu degerler gercek bir
# olcuma dayanmaz, yalnizca her arketipin farkli rejim uretmesi icindir.
_ARKETIP = {
    "kis":          dict(T_min=6,  T_max=13, RH=78, W_base=2.5, W_peak=4.0,
                         WDIR=200, FFMC0=70.0, DMC0=5.0,  DC0=40.0),
    "normal_yaz":   dict(T_min=21, T_max=30, RH=55, W_base=3.0, W_peak=6.5,
                         WDIR=310, FFMC0=86.0, DMC0=25.0, DC0=300.0),
    "sicak_meltem": dict(T_min=26, T_max=37, RH=38, W_base=4.0, W_peak=9.5,
                         WDIR=315, FFMC0=90.0, DMC0=60.0, DC0=550.0),
    "asiri":        dict(T_min=29, T_max=42, RH=22, W_base=5.5, W_peak=12.5,
                         WDIR=320, FFMC0=93.0, DMC0=110.0, DC0=750.0),
}
ARKETIP_ISIMLERI = list(_ARKETIP.keys())


def make_synthetic_day(arketip, date="2026-08-14"):
    """Arketip gun icin 24 saatlik sentetik seri. df.attrs['fwi_baslangic']
    varsayilan kuruluk durumunu tasir."""
    if arketip not in _ARKETIP:
        raise ValueError(f"Bilinmeyen arketip: {arketip}. Mevcut: {ARKETIP_ISIMLERI}")
    p = _ARKETIP[arketip]
    base = pd.Timestamp(date)
    rows = []
    for h in range(24):
        phase = math.cos((h - 15) / 24.0 * 2 * math.pi)
        T = p["T_min"] + (p["T_max"] - p["T_min"]) * (0.5 + 0.5 * phase)
        RH = p["RH"] + (p["T_max"] - T) * 1.2
        W = p["W_base"] + (p["W_peak"] - p["W_base"]) * math.exp(-((h - 16) ** 2) / 18.0)
        rows.append({"time": base + pd.Timedelta(hours=h),
                     "T": round(T, 1), "RH": round(min(98.0, RH), 1),
                     "W": round(W, 2), "W10": round(W * _W10_ORANI, 2),
                     "WDIR": p["WDIR"], "PRCP": 0.0})
    df = pd.DataFrame(rows)
    df.attrs["fwi_baslangic"] = dict(FFMC=p["FFMC0"], DMC=p["DMC0"], DC=p["DC0"])
    df.attrs["sentetik"] = arketip
    return df


# ==============================================================================
# 3) FWI HESABI (saatlik seri -> gunluk kodlar -> blok FWI)
# ==============================================================================
def daily_fwi_codes(df_hourly, wcfg=None, baslangic=None):
    """
    Saatlik seriden gunluk FWI kodlari (Van Wagner 1987).
    Gunluk girdiler: oglen T, RH, 10 m ruzgar (km/h); yagis = onceki gun
    13:00 -> bugun 12:00 toplami.
    Donus: DataFrame index=tarih, sutunlar FFMC, DMC, DC, ISI, BUI, FWI
    """
    wcfg = wcfg or WeatherConfig()
    df = df_hourly.set_index("time").sort_index()
    oglen = df[df.index.hour == wcfg.FWI_OGLEN_SAATI]
    # 24 saatlik yagis, oglende biten pencere
    yagis24 = df["PRCP"].rolling(24, min_periods=1).sum()

    s = dict(baslangic or dict(FFMC=_fwi.FFMC0, DMC=_fwi.DMC0, DC=_fwi.DC0))
    rows = []
    for ts, r in oglen.iterrows():
        out = _fwi.daily_step(float(r["T"]), float(r["RH"]), float(r["W10"]) * 3.6,
                              float(yagis24.loc[ts]), ts.month,
                              s["FFMC"], s["DMC"], s["DC"])
        s = dict(FFMC=out["FFMC"], DMC=out["DMC"], DC=out["DC"])
        rows.append(dict(tarih=ts.normalize(), **out))
    return pd.DataFrame(rows).set_index("tarih")


def _hourly_ffmc_series(df_hourly, ffmc_start):
    """Saatlik FFMC zinciri (Van Wagner 1977)."""
    f = ffmc_start
    out = []
    for _, r in df_hourly.iterrows():
        f = _fwi.ffmc_hourly(float(r["T"]), float(r["RH"]),
                             float(r["W10"]) * 3.6, float(r["PRCP"]), f)
        out.append(f)
    return np.array(out)


def day_block_fwi(df_hourly, date=None, wcfg=None):
    """
    Hedef gunun 12 blogu icin FWI.
      BUI  : hedef gunun gunluk DMC/DC'sinden (yavas degisen kuruluk zemini)
      FFMC : saatlik zincir, onceki gun oglen FFMC'sinden baslar
      ISI  : blok ortalama FFMC + blok ortalama 10 m ruzgari
      FWI  : fwi(ISI_blok, BUI_gun)
    Donus: (blok_df [blok, FFMC_blok, ISI_blok, FWI_blok], gun_kodlari dict)
    """
    wcfg = wcfg or WeatherConfig()
    df = df_hourly.sort_values("time").reset_index(drop=True)
    bas = df.attrs.get("fwi_baslangic")

    if bas is not None:                       # sentetik: tek gun + varsayim
        gun = df
        oglen = gun[gun["time"].dt.hour == wcfg.FWI_OGLEN_SAATI].iloc[0]
        ws = float(oglen["W10"]) * 3.6
        kod = _fwi.daily_step(float(oglen["T"]), float(oglen["RH"]), ws, 0.0,
                              oglen["time"].month, bas["FFMC"], bas["DMC"], bas["DC"])
        ffmc_onceki = bas["FFMC"]
    else:                                     # gercek veri: tarihce gerekir
        if date is None:
            raise ValueError("Gercek veride WEATHER_DATE verilmeli.")
        d = pd.Timestamp(date).normalize()
        if d < df["time"].min().normalize() or d > df["time"].max().normalize():
            raise ValueError(
                f"{date} hava verisinin disinda ({df['time'].min():%Y-%m-%d} -> "
                f"{df['time'].max():%Y-%m-%d}). Tarihi kontrol edin ya da veriyi "
                f"genisletin: python hava_hazirla.py --bas ... --bit ... --yeniden")
        gecmis = df[df["time"] < d + pd.Timedelta(days=1)]
        n_gun = (d - gecmis["time"].min().normalize()).days
        if n_gun < wcfg.FWI_MIN_ISINMA_GUN:
            print(f"  [UYARI] {date} oncesinde yalniz {n_gun} gun veri var; FWI "
                  f"kodlari en az {wcfg.FWI_MIN_ISINMA_GUN} gunluk gecmis ister "
                  f"(kuraklik hafizasi). Daha erken tarihten veri indirin.")
        kodlar = daily_fwi_codes(gecmis, wcfg)
        if d not in kodlar.index or (d - pd.Timedelta(days=1)) not in kodlar.index:
            raise ValueError(f"{date} icin FWI hesaplanamadi (eksik gun).")
        kod = kodlar.loc[d].to_dict()
        # Saatlik FFMC: serinin basindan kesintisiz zincir (season_block_fwi
        # ile ayni yontem -> esik hesabi ile birebir tutarli)
        gecmis = gecmis.reset_index(drop=True)
        ffmc_tum = _hourly_ffmc_series(gecmis, _fwi.FFMC0)
        maske = (gecmis["time"].dt.normalize() == d).to_numpy()
        gun = gecmis[maske]
        if len(gun) < 24:
            raise ValueError(f"{date} icin 24 saatlik veri yok ({len(gun)}).")
        ffmc_h = ffmc_tum[maske]

    if bas is not None:
        ffmc_h = _hourly_ffmc_series(gun, ffmc_onceki)
    gun = gun.reset_index(drop=True).copy()
    gun["FFMC_h"] = ffmc_h
    gun["blok"] = gun["time"].dt.hour // wcfg.BLOCK_HOURS

    bui = float(kod["BUI"])
    rows = []
    for b in range(wcfg.N_BLOCKS):
        sub = gun[gun["blok"] == b]
        ffmc_b = float(sub["FFMC_h"].mean())
        isi_b = _fwi.isi_index(ffmc_b, float(sub["W10"].mean()) * 3.6)
        rows.append(dict(blok=b, FFMC_blok=ffmc_b, ISI_blok=isi_b,
                         FWI_blok=_fwi.fwi_index(isi_b, bui)))
    return pd.DataFrame(rows), kod


# ==============================================================================
# 4) SAATLIK -> BLOK
# ==============================================================================
def build_day_blocks(df_hourly, date=None, wcfg=None):
    """
    12 blok: meteoroloji ozeti + FWI.
    Gercek veride df_hourly hedef gunden EN AZ ~60 gun oncesini icermeli.
    Sutunlar: blok, saat_bas, saat_bit, T_ort, T_max, RH_ort, W_ort, W_max,
              W10_ort, WDIR_ort, FFMC_blok, ISI_blok, FWI_blok,
              FFMC_gun, DMC_gun, DC_gun, BUI_gun, FWI_gun
    """
    wcfg = wcfg or WeatherConfig()
    df = df_hourly.copy()
    df.attrs = dict(df_hourly.attrs)
    if "W10" not in df.columns:
        df["W10"] = df["W"] * _W10_ORANI

    fwi_df, kod = day_block_fwi(df, date, wcfg)

    if date is not None and not df.attrs.get("fwi_baslangic"):
        df = df[df["time"].dt.normalize() == pd.Timestamp(date).normalize()]
    if len(df) < 24:
        raise ValueError(f"Gun icin 24 saatlik veri bekleniyor, {len(df)} bulundu.")
    df = df.sort_values("time").reset_index(drop=True)
    df["blok"] = df["time"].dt.hour // wcfg.BLOCK_HOURS

    rows = []
    for b in range(wcfg.N_BLOCKS):
        sub = df[df["blok"] == b]
        rad = np.deg2rad(sub["WDIR"].to_numpy(dtype=float))
        wdir = (math.degrees(math.atan2(np.sin(rad).mean(), np.cos(rad).mean()))
                + 360.0) % 360.0
        rows.append({
            "blok": b,
            "saat_bas": b * wcfg.BLOCK_HOURS,
            "saat_bit": (b + 1) * wcfg.BLOCK_HOURS,
            "T_ort": float(sub["T"].mean()), "T_max": float(sub["T"].max()),
            "RH_ort": float(sub["RH"].mean()),
            "W_ort": float(sub["W"].mean()), "W_max": float(sub["W"].max()),
            "W10_ort": float(sub["W10"].mean()),
            "WDIR_ort": float(wdir),
        })
    out = pd.DataFrame(rows).merge(fwi_df, on="blok")
    for k in ("FFMC", "DMC", "DC", "BUI", "FWI"):
        out[f"{k}_gun"] = float(kod[k])
    return out


# ==============================================================================
# 5) REJIM
# ==============================================================================
_ESIK_CACHE = {}


def fwi_thresholds(wcfg=None):
    """(t_normal, t_yuksek, t_kritik) ve kaynak etiketi."""
    wcfg = wcfg or WeatherConfig()
    if wcfg.FWI_ESIK_KAYNAGI == "yerel":
        yol = wcfg.FWI_ESIK_DOSYASI
        if yol in _ESIK_CACHE:
            return _ESIK_CACHE[yol]
        if not os.path.exists(yol):
            # [DUZELTME] Eskiden uyari verip EFFIS esikleriyle DEVAM ediyordu;
            # Kol B/C fark edilmeden yanlis esikle kosulabiliyordu.
            raise FileNotFoundError(
                f"Yerel FWI esik dosyasi yok: {yol}\n"
                f"  Once:  python hava_hazirla.py\n"
                f"  (Bilerek EFFIS esikleriyle calismak icin "
                f"WeatherConfig.FWI_ESIK_KAYNAGI = 'effis')")
        e = pd.read_csv(yol).set_index("yuzdelik")["FWI"]
        sonuc = ((float(e.loc[50]), float(e.loc[75]), float(e.loc[90])),
                 "yerel (Seferihisar p50/p75/p90)")
        _ESIK_CACHE[yol] = sonuc
        return sonuc
    if wcfg.FWI_ESIK_KAYNAGI != "effis":
        raise ValueError(f"FWI_ESIK_KAYNAGI 'yerel' | 'effis' olmali: "
                         f"{wcfg.FWI_ESIK_KAYNAGI!r}")
    return tuple(wcfg.EFFIS_ESIKLERI), "EFFIS (Avrupa)"


def fwi_class(fwi_value, esik):
    t_n, t_y, t_k = esik
    if fwi_value >= t_k:
        return "kritik"
    if fwi_value >= t_y:
        return "yuksek"
    if fwi_value >= t_n:
        return "normal"
    return "dusuk"


def annotate_regimes(blocks_df, wcfg=None):
    """rejim, tehlike, k, ucus_yasak, enerji_carpan sutunlarini ekler."""
    wcfg = wcfg or WeatherConfig()
    df = blocks_df.copy()
    esik, kaynak = fwi_thresholds(wcfg)
    df["tehlike"] = df["FWI_blok"].apply(lambda v: fwi_class(v, esik))
    df["ucus_yasak_ham"] = df["W_max"] > wcfg.W_NOFLY      # fiziksel durum (her zaman)
    if wcfg.REJIM_ENABLED:
        df["ucus_yasak"] = df["ucus_yasak_ham"]
        df["rejim"] = np.where(df["ucus_yasak"], "ucus_disi", df["tehlike"])
    else:
        df["ucus_yasak"] = False
        df["rejim"] = "statik"
    df["k"] = df["rejim"].map(wcfg.K)
    df["enerji_carpan"] = df["W_ort"].apply(lambda w: energy_scale(w, wcfg))
    df.attrs["esik"] = esik
    df.attrs["esik_kaynagi"] = kaynak
    return df


# ==============================================================================
# 6) ENERJI CARPANI
# ==============================================================================
class ZengM30T:
    """
    Zeng, Xu & Zhang (2019), IEEE TWC, Denk. 6 -- doner kanat itki gucu:

      P(V) = P0 (1 + 3V^2/U_tip^2)
           + Pi ( sqrt(1 + V^4/(4 v0^4)) - V^2/(2 v0^2) )^(1/2)
           + 1/2 d0 rho s A V^3

    DJI M30T'ye uyarlama (uretici verisi, DJI M30 Serisi teknik ozellikleri):
      kutle 3.77 kg; 4 rotor; pervane 1671 (~16 inc cap);
      maks. havada asili kalma 36 dk, maks. ucus suresi 41 dk.
    Varsayimlar (yayimlanmamis): 2 kanat/rotor, kanat genisligi 3.5 cm,
      rotor hizi 3600 dev/dk; delta=0.012 ve k=0.1 Zeng vd. Tablo I'den.
    Kalibrasyon: d0 (govde surukleme orani), en verimli hizdaki guc /
      asili kalma gucu = 36/41 olacak sekilde cozulur (ayni batarya, iki
      sure -> guc orani). Varsayimlar degistirildiginde (3000-4200 dev/dk,
      3-4 cm genislik, farkli kalibrasyon hizi) 10 m/s ruzgarda carpan
      1.60-1.83 araliginda kalmaktadir.
    """
    RHO = 1.225
    KUTLE_KG = 3.77
    N_ROTOR = 4
    PERVANE_CAP_M = 16 * 0.0254
    N_KANAT = 2
    KANAT_GENISLIK_M = 0.035
    RPM = 3600.0
    DELTA = 0.012
    K_IND = 0.1
    HOVER_DK = 36.0
    UCUS_DK = 41.0

    def __init__(self):
        W = self.KUTLE_KG * 9.81
        R = self.PERVANE_CAP_M / 2.0
        self.A = self.N_ROTOR * math.pi * R ** 2
        self.s = self.N_KANAT * self.KANAT_GENISLIK_M / (math.pi * R)
        om = self.RPM * 2.0 * math.pi / 60.0
        self.U_tip = om * R
        self.v0 = math.sqrt(W / (2.0 * self.RHO * self.A))
        self.P0 = self.DELTA / 8.0 * self.RHO * self.s * self.A * om ** 3 * R ** 3
        self.Pi = (1.0 + self.K_IND) * W ** 1.5 / math.sqrt(2.0 * self.RHO * self.A)
        self.d0 = self._kalibre_d0()

    def P(self, V, d0=None):
        d0 = self.d0 if d0 is None else d0
        V = np.asarray(V, dtype=float)
        ind = np.sqrt(np.sqrt(1.0 + V ** 4 / (4.0 * self.v0 ** 4))
                      - V ** 2 / (2.0 * self.v0 ** 2))
        return (self.P0 * (1.0 + 3.0 * V ** 2 / self.U_tip ** 2) + self.Pi * ind
                + 0.5 * d0 * self.RHO * self.s * self.A * V ** 3)

    def _kalibre_d0(self):
        hedef = self.HOVER_DK / self.UCUS_DK
        Vs = np.linspace(0.0, 23.0, 2301)
        f = lambda d: float(self.P(Vs, d).min() / self.P(0.0, d)) - hedef
        lo, hi = 1e-3, 50.0
        for _ in range(100):                       # ikiye bolme
            mid = 0.5 * (lo + hi)
            if f(lo) * f(mid) <= 0:
                hi = mid
            else:
                lo = mid
        return 0.5 * (lo + hi)


_ZENG = None
_SCALE_CACHE = {}


def _zeng():
    global _ZENG
    if _ZENG is None:
        _ZENG = ZengM30T()
    return _ZENG


def _energy_model(wcfg):
    m = wcfg.ENERGY_MODEL
    if m == "otomatik":
        return "zeng_m30t" if float(wcfg.ENERGY_KAPPA) > 0 else "kapali"
    return m


def energy_scale(w_ms, wcfg=None):
    """
    Blok ortalama 100 m ruzgarinda ucus enerjisi carpani.

    Yer hizi V_CRUISE'da sabit; azimutu theta olan bir kenarda gereken hava
    hizi v_a = sqrt((V - w cos th)^2 + (w sin th)^2). Kenar suresi d/V sabit
    oldugundan enerji P(v_a) ile orantilidir:
        scale(w) = E_theta[ P(v_a) ] / P(V)
    Tum yonler uzerinden beklenen deger alinir (her kenarin azimutunu modele
    tasimamak icin); P konveks oldugundan karsi ruzgar maliyeti arka ruzgar
    kazancindan fazladir ve ortalama >= 1'dir.

    ENERGY_MODEL:
      "zeng_m30t" : P = ZengM30T.P        (Zeng vd. 2019; Thibbotuwawa vd. 2019)
      "kappa"     : P = 1 + KAPPA (v/V)^3 (sadelestirilmis; duyarlilik icin)
      "kapali"    : 1.0
    """
    wcfg = wcfg or WeatherConfig()
    model = _energy_model(wcfg)
    if model == "kapali":
        return 1.0
    w = float(w_ms)
    key = (model, round(w, 3), round(float(wcfg.ENERGY_KAPPA), 4),
           wcfg.N_DIR_SAMPLES, round(wcfg.V_CRUISE, 3))
    if key in _SCALE_CACHE:
        return _SCALE_CACHE[key]

    V = wcfg.V_CRUISE
    th = np.linspace(0.0, 2.0 * math.pi, wcfg.N_DIR_SAMPLES, endpoint=False)
    v_a = np.sqrt((V - w * np.cos(th)) ** 2 + (w * np.sin(th)) ** 2)
    if model == "zeng_m30t":
        z = _zeng()
        scale = float(z.P(v_a).mean() / z.P(V))
    elif model == "kappa":
        k = float(wcfg.ENERGY_KAPPA)
        scale = float((1.0 + k * (v_a / V) ** 3).mean() / (1.0 + k))
    else:
        raise ValueError(f"Bilinmeyen ENERGY_MODEL: {model!r}")
    scale = max(1.0, min(wcfg.ENERGY_SCALE_CAP, scale))
    _SCALE_CACHE[key] = scale
    return scale


def energy_scale_table(winds=(0, 2, 4, 6, 8, 10, 12)):
    """Enerji modellerinin karsilastirma tablosu (rapor icin)."""
    modeller = [("zeng_m30t", None), ("kappa", 0.5), ("kappa", 0.8)]
    print("=" * 66)
    print(" ENERJI CARPANI -- ruzgar (100 m) -> ucus enerjisi kac katina cikar")
    print("=" * 66)
    print(f"{'W (m/s)':>9}{'Zeng-M30T':>14}{'kappa=0.5':>14}{'kappa=0.8':>14}")
    print("-" * 66)
    for w in winds:
        row = f"{w:>9.1f}"
        for m, k in modeller:
            c = WeatherConfig()
            c.ENERGY_MODEL = m
            if k is not None:
                c.ENERGY_KAPPA = k
            row += f"{energy_scale(w, c):>14.3f}"
        print(row)
    z = _zeng()
    print("-" * 66)
    print(f"  Zeng-M30T kalibrasyonu: d0={z.d0:.2f}, esdeger duz plaka alani "
          f"{z.d0 * z.s * z.A:.3f} m2, P(15)/P(asili)={float(z.P(15.0) / z.P(0.0)):.2f}")
    print("=" * 66)


# ==============================================================================
# 7) ANA URETICI
# ==============================================================================
def build_block_max_interval(base_max_interval, blocks_df, wcfg=None):
    """
    Cikti:
      MI    : {(hex_id, blok): dakika}
      REG   : {blok: rejim_adi}
      NOFLY : {blok: bool}
      SCALE : {blok: enerji_carpani}
    """
    wcfg = wcfg or WeatherConfig()
    if "rejim" not in blocks_df.columns:
        blocks_df = annotate_regimes(blocks_df, wcfg)
    MI, REG, NOFLY, SCALE = {}, {}, {}, {}
    for _, row in blocks_df.iterrows():
        b = int(row["blok"])
        REG[b] = row["rejim"]
        NOFLY[b] = bool(row["ucus_yasak"])
        SCALE[b] = float(row["enerji_carpan"])
        k = float(row["k"])
        for h, base in base_max_interval.items():
            MI[(h, b)] = max(wcfg.MAXINT_FLOOR, base * k)
    return MI, REG, NOFLY, SCALE


def max_interval_for_block(MI, hex_ids, b):
    return {i: MI[(i, b)] for i in hex_ids}


# ==============================================================================
# 8) RAPORLAMA
# ==============================================================================
def print_day_summary(blocks_df, base_max_interval=None, wcfg=None):
    wcfg = wcfg or WeatherConfig()
    if "rejim" not in blocks_df.columns:
        blocks_df = annotate_regimes(blocks_df, wcfg)
    esik = blocks_df.attrs.get("esik")
    print("=" * 88)
    print(" HAVA PROFILI - 24 SAAT / 12 BLOK")
    if esik:
        print(f" FWI esikleri ({blocks_df.attrs.get('esik_kaynagi')}): "
              f"normal>={esik[0]:.1f}  yuksek>={esik[1]:.1f}  kritik>={esik[2]:.1f}")
    print(f" Gunluk kodlar: FFMC={blocks_df['FFMC_gun'].iloc[0]:.1f}  "
          f"DMC={blocks_df['DMC_gun'].iloc[0]:.1f}  DC={blocks_df['DC_gun'].iloc[0]:.0f}  "
          f"BUI={blocks_df['BUI_gun'].iloc[0]:.1f}  FWI(oglen)={blocks_df['FWI_gun'].iloc[0]:.1f}")
    print(f" Enerji modeli: {_energy_model(wcfg)}"
          + (f" (KAPPA={wcfg.ENERGY_KAPPA})" if _energy_model(wcfg) == "kappa" else ""))
    print("=" * 88)
    print(f"{'Blok':>5} {'Saat':>6} {'T_max':>6} {'RH':>5} {'W10':>5} {'W100max':>8} "
          f"{'FFMC':>6} {'FWI':>6} {'Tehlike':>8} {'Rejim':>10} {'k':>5} {'E.carp':>7}")
    print("-" * 88)
    for _, r in blocks_df.iterrows():
        saat = f"{int(r['saat_bas']):02d}-{int(r['saat_bit']):02d}"
        print(f"{int(r['blok'])+1:>5} {saat:>6} {r['T_max']:>6.1f} {r['RH_ort']:>5.0f} "
              f"{r['W10_ort']:>5.1f} {r['W_max']:>8.1f} {r['FFMC_blok']:>6.1f} "
              f"{r['FWI_blok']:>6.1f} {r['tehlike']:>8} {r['rejim']:>10} "
              f"{r['k']:>5.2f} {r['enerji_carpan']:>7.3f}")
    print("-" * 88)
    sayim = blocks_df["rejim"].value_counts()
    print("  Rejim dagilimi : " + ", ".join(f"{k}={int(v)}" for k, v in sayim.items()))
    n_nofly = int(blocks_df["ucus_yasak"].sum())
    print(f"  Ucus disi blok : {n_nofly}/{len(blocks_df)}")
    cakisma = int(((blocks_df["tehlike"].isin(["yuksek", "kritik"]))
                   & blocks_df["ucus_yasak_ham"]).sum())
    if cakisma:
        print(f"  [BULGU] {cakisma} blokta tehlike yuksek/kritik AMA ruzgar "
              f"nedeniyle ucus yok (gozetim acigi).")
    if base_max_interval:
        mi = [max(wcfg.MAXINT_FLOOR, b * k)
              for b in base_max_interval.values() for k in blocks_df["k"]]
        print(f"  Taban maxint   : {min(base_max_interval.values()):.0f} - "
              f"{max(base_max_interval.values()):.0f} dk")
        print(f"  Dinamik maxint : {min(mi):.0f} - {max(mi):.0f} dk")
    print("=" * 88)


def export_regime_csv(blocks_df, path, wcfg=None):
    if "rejim" not in blocks_df.columns:
        blocks_df = annotate_regimes(blocks_df, wcfg)
    blocks_df.to_csv(path, index=False, encoding="utf-8")
    return path


# ==============================================================================
# 9) YEREL ESIK VE GUN SECIMI (hava_hazirla.py kullanir)
# ==============================================================================
def season_block_fwi(df_hourly, aylar=(6, 7, 8, 9), wcfg=None):
    """
    Cok yillik saatlik seriden, secilen aylardaki TUM gunlerin blok FWI'si.
    Gunluk kodlar seri boyunca kesintisiz hesaplanir (ilk 60 gun isinma).
    Donus: DataFrame [tarih, blok, FWI_blok, W_max, W_ort, FWI_gun]
    """
    wcfg = wcfg or WeatherConfig()
    df = df_hourly.sort_values("time").reset_index(drop=True)
    kodlar = daily_fwi_codes(df, wcfg)
    ffmc_h = _hourly_ffmc_series(df, _fwi.FFMC0)
    df = df.assign(FFMC_h=ffmc_h, tarih=df["time"].dt.normalize(),
                   blok=df["time"].dt.hour // wcfg.BLOCK_HOURS)
    ilk = df["tarih"].min() + pd.Timedelta(days=wcfg.FWI_MIN_ISINMA_GUN)
    df = df[(df["tarih"] >= ilk) & (df["time"].dt.month.isin(aylar))]
    g = df.groupby(["tarih", "blok"]).agg(
        FFMC=("FFMC_h", "mean"), W10=("W10", "mean"),
        W_max=("W", "max"), W_ort=("W", "mean")).reset_index()
    g = g.join(kodlar[["BUI", "FWI"]].rename(columns={"FWI": "FWI_gun"}), on="tarih")
    g["FWI_blok"] = [
        _fwi.fwi_index(_fwi.isi_index(f, w * 3.6), b)
        for f, w, b in zip(g["FFMC"], g["W10"], g["BUI"])]
    return g.dropna(subset=["FWI_blok"])


def local_thresholds(blok_fwi, yuzdelikler=(50, 75, 90)):
    """Blok FWI dagiliminin yuzdelikleri."""
    return pd.DataFrame({"yuzdelik": list(yuzdelikler),
                         "FWI": [float(np.percentile(blok_fwi["FWI_blok"], p))
                                 for p in yuzdelikler]})


def select_days(blok_fwi, gun_basina=3, wcfg=None, yuzdelikler=(50, 75, 90)):
    """
    Her tehlike sinifindan temsilci GERCEK gunler secer.
    Gunun tehlike duzeyi = 12 blok FWI'sinin medyani. Gunler bu degerin
    GUN DUZEYINDEKI yuzdeliklerine gore siniflanir (en sakin %50 dusuk,
    %50-75 normal, %75-90 yuksek, en tehlikeli %10 kritik), boylece her
    siniftan gun bulunur. (Bloklarin rejimi ise kosumda blok esikleriyle
    ayrica belirlenir; bir 'kritik gun'un gece bloklari dusuk olabilir.)
    Her siniftan, o sinifin medyanina en yakin gunler secilir (tipik gunler).
    Donus: (tum_gunler, secilen_gunler, gun_esikleri)
    """
    wcfg = wcfg or WeatherConfig()
    gun = blok_fwi.groupby("tarih").agg(
        FWI_medyan=("FWI_blok", "median"), FWI_maks=("FWI_blok", "max"),
        ucus_disi_blok=("W_max", lambda s: int((s > wcfg.W_NOFLY).sum())),
        W_maks=("W_max", "max")).reset_index()
    gun_esik = tuple(float(np.percentile(gun["FWI_medyan"], p)) for p in yuzdelikler)
    gun["sinif"] = gun["FWI_medyan"].apply(lambda v: fwi_class(v, gun_esik))
    secim = []
    for sinif in ["dusuk", "normal", "yuksek", "kritik"]:
        alt = gun[gun["sinif"] == sinif]
        if alt.empty:
            continue
        med = alt["FWI_medyan"].median()
        alt = alt.assign(_d=(alt["FWI_medyan"] - med).abs()).sort_values(["_d", "tarih"])
        secim.append(alt.head(gun_basina).drop(columns="_d"))
    return gun, pd.concat(secim).reset_index(drop=True), gun_esik


def fire_validation(gun_df, yangin_csv):
    """
    Gecmis yangin tarihlerini gun tehlike siniflariyla karsilastirir
    (devir ozeti Bolum 7, acik madde 1: "gercek yangin verisi").

    gun_df     : select_days() ciktisi (tarih, sinif, ...) -- sezon gunleri
    yangin_csv : 'tarih' (YYYY-AA-GG) sutunlu OGM kaydi veya NASA FIRMS
                 disa aktarimi ('acq_date'). Pilot alana / ilceye gore ONCEDEN
                 filtrelenmis olmali; FIRMS orman disi isil noktalari da icerir.
    Donus: DataFrame [sinif, yangin_gunleri_pct, tum_gunler_pct, oran]
      oran > 1 : o sinifta yangin, sinifin gun payindan sik gorulmus.
    Esikler isabetliyse yuksek/kritik siniflarda oran belirgin > 1 olmalidir.
    """
    y = pd.read_csv(yangin_csv)
    y.columns = y.columns.str.strip().str.replace("\ufeff", "")
    kol = "tarih" if "tarih" in y.columns else "acq_date" if "acq_date" in y.columns else None
    if kol is None:
        raise ValueError(f"{yangin_csv}: 'tarih' veya 'acq_date' sutunu yok.")
    tarihler = pd.to_datetime(y[kol]).dt.normalize().drop_duplicates()
    g = gun_df.assign(tarih=pd.to_datetime(gun_df["tarih"]).dt.normalize())
    yg = g[g["tarih"].isin(tarihler)]
    rows = []
    for s in ["dusuk", "normal", "yuksek", "kritik"]:
        a = 100.0 * (yg["sinif"] == s).mean() if len(yg) else float("nan")
        b = 100.0 * (g["sinif"] == s).mean()
        rows.append(dict(sinif=s, yangin_gunleri_pct=a, tum_gunler_pct=b,
                         oran=a / b if b > 0 else float("nan")))
    out = pd.DataFrame(rows)
    out.attrs["n_yangin_gunu"] = int(len(tarihler))
    out.attrs["n_eslesen"] = int(len(yg))
    return out


# ==============================================================================
# TEST
# ==============================================================================
if __name__ == "__main__":
    energy_scale_table()
    demo = {f"H{i}": 180.0 + 6.0 * (i % 31) for i in range(1, 45)}
    for model in ("kapali", "zeng_m30t"):
        for arketip in ARKETIP_ISIMLERI:
            c = WeatherConfig()
            c.ENERGY_MODEL = model
            c.FWI_ESIK_KAYNAGI = "effis"
            blocks = annotate_regimes(build_day_blocks(make_synthetic_day(arketip), wcfg=c), c)
            if model == "zeng_m30t":
                print(f"\n###  {arketip.upper()}  ###")
                print_day_summary(blocks, demo, c)
            MI, REG, NOFLY, SCALE = build_block_max_interval(demo, blocks, c)
            assert len(MI) == len(demo) * c.N_BLOCKS
    print("\n[OK] weather.py v2 tum arketiplerde calisti.")
