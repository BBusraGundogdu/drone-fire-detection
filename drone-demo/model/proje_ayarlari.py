# -*- coding: utf-8 -*-
"""
================================================================================
PROJE_AYARLARI.PY  --  Tum scriptlerin ortak ayarlari (TEK KAYNAK)
================================================================================
Istasyon koordinatlari, veri dosyalari, dron dagilimlari ve klasor yapisi
yalnizca BURADA tanimlidir. Diger tum scriptler buradan okur.

Neden: Duzeltilmis risk haritasina gecildiginde eski istasyon koordinatlari
5 ayri dosyada elle yazili kalmisti (partition_zones, v25 runner, solution,
convert_110hex, warm_start). Bir degisikligin her yere ulasmasi icin hepsi
artik bu dosyayi kullanir.

KLASOR YAPISI
  drone_proje/
    proje_ayarlari.py, ktsdp_v27.py, weather.py, risk_*_yeni.csv
    partition_zones.py, v25_zone_runner.py, aggregate_zones.py
    alns/  (UGKA / ALNS)
    sonuclar/                    <- tum ciktilar burada olusur
      44hex/kolA/ ...            <- ktsdp_v27 (her kol / gun ayri klasor)
      110hex/kolA/ ...
      110hex_aggregate/kolA/     <- convert_110hex_to_aggregate.py
      340hex_zones/              <- partition_zones.py (zone CSV + harita)
      340hex_zones/kolA/zone_S1_results/ ... aggregate/   <- V25
      alns_340/kolA/, alns_110/kolA/                     <- UGKA
================================================================================
"""

import os

ROOT = os.path.dirname(os.path.abspath(__file__))

# ==============================================================================
# VERI
# ==============================================================================
RISK_CSV = {
    "44":  os.path.join(ROOT, "risk_44_yeni.csv"),
    "110": os.path.join(ROOT, "risk_110_yeni.csv"),
    "340": os.path.join(ROOT, "risk_340_yeni.csv"),
}

# ==============================================================================
# ISTASYONLAR  (duzeltilmis risk haritasi; 340 hucre, k-ortalamalar k=3 +
# risk-agirlikli cografi merkez). Eski degerler (KULLANMAYIN):
#   S1 38.188180/26.779120, S2 38.179069/26.784845, S3 38.188075/26.791065
# ==============================================================================
STATIONS = [
    {"id": "S1", "lat": 38.181519, "lon": 26.779064, "color": "#E63946"},
    {"id": "S2", "lat": 38.190135, "lon": 26.784898, "color": "#457B9D"},
    {"id": "S3", "lat": 38.181385, "lon": 26.791227, "color": "#2A9D8F"},
]
STATION_IDS = [s["id"] for s in STATIONS]
STATION_COORDS = {s["id"]: {"lat": s["lat"], "lon": s["lon"]} for s in STATIONS}


def station(sid):
    return next(dict(s) for s in STATIONS if s["id"] == sid)


# ==============================================================================
# DRON DAGILIMLARI
# ==============================================================================
# ktsdp_v27 (tam MILP) -- olcege gore
DRONES_HOME = {
    # 44: V26 ile ayni (7 dron)
    "44": {"D1": "S1", "D2": "S1", "D3": "S1",
           "D4": "S2", "D5": "S2",
           "D6": "S3", "D7": "S3"},
    # 110: tezdeki Pareto-optimal N_d=9 (3-3-3). alns_main_110hex.py ve
    # convert_110hex_to_aggregate.py bu dagilimi bekler.
    "110": {"D1": "S1", "D2": "S1", "D3": "S1",
            "D4": "S2", "D5": "S2", "D6": "S2",
            "D7": "S3", "D8": "S3", "D9": "S3"},
}

# V25 zone runner (340, her bolge ayri MILP). Eski V25.1 degerleri.
# [ACIK MADDE] Yeni istasyonlarla bolge buyuklukleri degisti
# (partition_zones.py ciktisina bakin); dagilim yeniden gozden gecirilmeli.
ZONE_DRONES_V25 = {"S1": 10, "S2": 12, "S3": 9}

# UGKA/ALNS (340). V25'ten bir fazla bostaki dron eklenebilir (ALNS onu
# kullanabilir). Eski warm_start.py degerleri korunmustur.
# Not: V25'te bolgede olmayan dron ALNS'e bos (idle) olarak girer.
ZONE_DRONES_ALNS = {"S1": 10, "S2": 12, "S3": 10}

# [V29] Bolge dron sayilari, doluluk orani %60 hedefiyle (Kol A ihtiyaci /
# (5 ziyaret x dron) <= 0.60). 110 hucre / 15 dron (%61) ile ayni hedef.
# Eski V25 sayilari (toplam 31) yeni veriyle ~%100 doluluga denk geliyor.
ZONE_DRONES_V29 = {"S1": 16, "S2": 20, "S3": 15}

# ==============================================================================
# KLASORLER
# ==============================================================================
SONUC_DIR = os.path.join(ROOT, "sonuclar")
ZONE_DIR = os.path.join(SONUC_DIR, "340hex_zones")

# Hangi kol/gun sonucunun sonraki adimlara (V25 birlestirme, UGKA) girdi
# olacagi. ktsdp_v27.kol_etiketi() ile ayni bicim: "kolA",
# "kolB_normal_yaz", "kolC_2025-08-14" ...
VARSAYILAN_ETIKET = "kolA"


def zone_csv(zone_id):
    """partition_zones.py ciktisi (kol'dan bagimsiz)."""
    return os.path.join(ZONE_DIR, f"340hex_{zone_id}_zone.csv")


def zone_result_dir(zone_id, etiket=VARSAYILAN_ETIKET):
    return os.path.join(ZONE_DIR, etiket, f"zone_{zone_id}_results")


def zone_aggregate_dir(etiket=VARSAYILAN_ETIKET):
    return os.path.join(ZONE_DIR, etiket, "aggregate")


def ktsdp_result_dir(scale, etiket=VARSAYILAN_ETIKET):
    return os.path.join(SONUC_DIR, f"{scale}hex", etiket)


def agg110_dir(etiket=VARSAYILAN_ETIKET):
    return os.path.join(SONUC_DIR, "110hex_aggregate", etiket)


def alns_output_dir(scale, etiket=VARSAYILAN_ETIKET):
    return os.path.join(SONUC_DIR, f"alns_{scale}", etiket)
