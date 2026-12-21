# -*- coding: utf-8 -*-
"""
================================================================================
V25 - MATHEURISTIC ZONE RUNNER  (V27 surumu: ortak model + Gurobi + hava)
================================================================================
Amac:
  340 hex tam olcekte saf MILP yetmedigi icin SPATIAL DECOMPOSITION
  matheuristic:
    1) partition_zones.py: 340 hex -> 3 istasyon merkezli Voronoi bolgesi
    2) BU SCRIPT: her bolgeyi bagimsiz alt-MILP olarak cozer
    3) aggregate_zones.py: bolge sonuclarini birlestirir

ESKI V25'E GORE DEGISIKLIKLER
  - Model kopyasi KALDIRILDI. solve_block ve ana dongu ktsdp_v27'den gelir.
    Eski V25'in solve_block'u, V26'nin no_fly=False / energy_scale=1.0
    haliyle birebir ayniydi (karsilastirilarak dogrulandi); dolayisiyla
    matematik degismedi, yalnizca tek yerde tutuluyor.
  - Cozucu: Gurobi (ktsdp_v27.Config.SOLVER), Kol A/B/C hava
    rejimi (ktsdp_v27.Config.KOL) 340 olcekte de calisir.
  - Istasyonlar, zone CSV yollari ve dron sayilari proje_ayarlari.py'den.
    (Eski V25'te ESKI istasyon koordinatlari ve ESKI veri kaliyordu.)
  - Ana dosyadaki SyntaxError (tek basina '.') giderildi.
  - Lisans hatasinda ktsdp_v27 kosumu ilk blokta durdurur.

KORUNAN AYARLAR (eski V25 ile ayni)
  - Bolge basina tek istasyon, tum dronlar o istasyondan
  - K_HEX_NEIGHBORS=10, TIME_LIMIT=900 s, MIP_GAP=0.20, STATION_LIMIT_PCT=3.5
  - Dron sayilari: proje_ayarlari.ZONE_DRONES_V25 (S1:10, S2:12, S3:9)

[V29] GUNCEL MODEL (44 / 110 ile ayni)
  - Uc maliyet acik (agirlik 6), ilk ziyaret odulu, sicak baslangic.
  - Blok suresi 600 s (110 ile ayni), dron sayilari PA.ZONE_DRONES_V29
    (doluluk %60 hedefi: S1 16, S2 20, S3 15).
  - Ziyaret araliklari 340'in ORTAK risk araligindan hesaplanir; bolgelere
    bolmek kurallari degistirmez.
  - Biten bolge atlanir, eksik kalan bastan kosulur; her bolgenin ekran
    ciktisi kosum_log.txt'ye yazilir.

KULLANIM
  Once:  python partition_zones.py
  Sonra: python v25_zone_runner.py hepsi A                (Kol A, 3 bolge)
         python v25_zone_runner.py hepsi B 2017-09-02     (Kol B, bir gun)
         python v25_zone_runner.py S1 A                   (tek bolge)
         python v25_zone_runner.py hepsi A --kural        (yalniz basit kural)
  Sonra: python aggregate_zones.py kolA_uc6_ilk kolA_uc6_ilk_d15
================================================================================
"""

import os
import re
import sys
import time
import traceback

import pandas as pd

import proje_ayarlari as PA
import ktsdp_v27 as K


# ==============================================================================
# AYARLAR
# ==============================================================================
ZONE_ID = "S1"      # "S1" | "S2" | "S3" | "hepsi"  (komut satiri argumani onceliklidir)
KOL     = None      # None -> ktsdp_v27.Config.KOL;  "A" | "B" | "C" ile ezilebilir

ZONE_SOLVER = {
    "K_HEX_NEIGHBORS":      10,
    "TIME_LIMIT_PER_BLOCK": 600,    # [V29] 110 ile ayni (900 s bolge basina ~3 saat ederdi)
    "MIP_GAP":              0.20,
    "STATION_LIMIT_PCT":    3.5,
    # [V29] guncel model
    "UC_MALIYET":           True,
    "UC_AGIRLIK":           6.0,
    "ZIYARET_ODULU":        "ilk",
    "WARM_START":           True,
}
ZONE_DRONES = PA.ZONE_DRONES_V29

# Ciktilara "zone" sutunu eklenecek dosyalar (aggregate_zones + UGKA bekler)
_ZONE_TAGGED_CSV = ["blok_ozet.csv", "hareketler.csv", "denetimler.csv",
                    "sarjlar.csv", "hex_ziyaret_ozet.csv", "soket_kullanim.csv"]


# ==============================================================================
def _risk_araligi_340():
    """340 hucrenin ortak risk araligi (ziyaret araliklari bolgeden bagimsiz olsun)."""
    r = pd.read_csv(PA.RISK_CSV["340"])["TOPLAM_RISK"].astype(float)
    return float(r.min()), float(r.max())


def make_zone_config(zone_id, kol=None, tarih=None):
    """ktsdp_v27.Config'in bolgeye uyarlanmis kopyasi."""
    if zone_id not in PA.STATION_IDS:
        raise ValueError(f"Bilinmeyen bolge: {zone_id!r}")
    csv_path = PA.zone_csv(zone_id)
    if not os.path.exists(csv_path):
        raise FileNotFoundError(
            f"Zone CSV yok: {csv_path}\n  Once 'python partition_zones.py' calistirin.")

    cfg = K.Config()
    if kol is not None:
        cfg.KOL = kol
    if tarih is not None:
        cfg.WEATHER_MODE = "csv"
        cfg.WEATHER_DATE = tarih
    st = PA.station(zone_id)
    n_drones = ZONE_DRONES[zone_id]

    cfg.HEX_CSV     = csv_path
    cfg.SCALE_NAME  = f"340 / bolge {zone_id}"
    cfg.STATIONS    = [{"id": st["id"], "lat": st["lat"], "lon": st["lon"]}]
    cfg.DRONES_HOME = {f"D{i + 1}": zone_id for i in range(n_drones)}
    for k, v in ZONE_SOLVER.items():
        setattr(cfg, k, v)
    cfg.RISK_ARALIGI = _risk_araligi_340()

    # Cikti: sonuclar/340hex_zones/<etiket>/zone_S1_results
    # (dron sayisi bolgeye gore degistigi icin etiketteki _d<n> eki atilir)
    K.apply_kol(cfg)
    cfg.ETIKET = re.sub(r"_d\d+$", "", K.kol_etiketi(cfg))
    cfg.OUTPUT_DIR = PA.zone_result_dir(zone_id, cfg.ETIKET)
    cfg.OUTPUT_DIR_SABIT = True
    return cfg


def _blok_sayisi(d):
    try:
        return len(pd.read_csv(os.path.join(d, "blok_ozet.csv")))
    except Exception:
        return 0


class _Tee:
    def __init__(self, *a):
        self.a = a

    def write(self, x):
        for s in self.a:
            try:
                s.write(x)
            except Exception:
                pass

    def flush(self):
        for s in self.a:
            try:
                s.flush()
            except Exception:
                pass


def run_zone(zone_id, kol=None, tarih=None):
    cfg = make_zone_config(zone_id, kol, tarih)
    print(f"\n{'#' * 78}\n#  BOLGE {zone_id}: {len(cfg.DRONES_HOME)} dron, "
          f"istasyon {zone_id} | {cfg.ETIKET} | {time.strftime('%d.%m %H:%M')}\n{'#' * 78}")
    mevcut = _blok_sayisi(cfg.OUTPUT_DIR)
    if mevcut >= cfg.N_BLOCKS:
        print("  Zaten var -> atlandi (yeniden icin klasoru silin).")
        return cfg.OUTPUT_DIR
    if mevcut > 0:
        print(f"  Onceki kosum eksik ({mevcut}/{cfg.N_BLOCKS} blok) -> bastan kosuluyor.")
    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)
    log = open(os.path.join(cfg.OUTPUT_DIR, "kosum_log.txt"), "w", encoding="utf-8")
    eo, ee = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _Tee(eo, log), _Tee(ee, log)
    try:
        out = K.main(cfg)
    except Exception:
        traceback.print_exc()
        out = None
    finally:
        sys.stdout, sys.stderr = eo, ee
        log.close()
    if out is not None and _blok_sayisi(out) < cfg.N_BLOCKS:
        print(f"  [UYARI] Bolge {zone_id} EKSIK ({_blok_sayisi(out)}/{cfg.N_BLOCKS} blok). "
              f"Ayrinti: {os.path.join(out, 'kosum_log.txt')}. Ayni komutla yeniden deneyin.")
    if out is None:
        print(f"  [UYARI] Bolge {zone_id} icin hicbir blok cozulmedi.")
        return None

    # "zone" sutunu ekle (aggregate_zones.py ve UGKA warm_start bekler)
    for fname in _ZONE_TAGGED_CSV:
        fpath = os.path.join(out, fname)
        if not os.path.exists(fpath):
            continue
        try:
            df = pd.read_csv(fpath)
        except pd.errors.EmptyDataError:
            continue
        if "zone" not in df.columns:
            df.insert(0, "zone", zone_id)
            df.to_csv(fpath, index=False, encoding="utf-8")

    print(f"  [V25] Bolge {zone_id} sonuclari: {out}")
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--kural" in argv:                     # [V29] yalnizca baslangic plani
        ZONE_SOLVER["SADECE_KURAL"] = True
    argv = [a for a in argv if not a.startswith("--")]
    secim = argv[0] if argv else ZONE_ID
    kol = argv[1].upper() if len(argv) > 1 else KOL
    tarih = argv[2] if len(argv) > 2 else None
    if kol in ("B", "C") and tarih is None:
        print("Kol B/C icin tarih gerekli, ornek: python v25_zone_runner.py hepsi B 2017-09-02")
        sys.exit(1)
    zones = PA.STATION_IDS if secim.lower() == "hepsi" else [secim.upper()]
    etiket = None
    for z in zones:
        run_zone(z, kol, tarih)
        etiket = make_zone_config(z, kol, tarih).ETIKET
    print(f"\nSonraki adim: python aggregate_zones.py {etiket}")


if __name__ == "__main__":
    main()
