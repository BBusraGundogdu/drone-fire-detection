# -*- coding: utf-8 -*-
"""
================================================================================
ALNS_TOHUM.PY  --  ALNS'in farklı rastgele sayı tohumlarıyla tekrarı (44 hücre)
================================================================================
Normal, yüksek ve kritik gün; Kol B ve C; tohum 1 ve 7 -> 12 koşum (her biri
20 dk, toplam ~4 saat). Kritik gün için tohum 42 de yeniden koşulur (2 koşum),
çünkü eski sürümde arama kritik günde erken duruyordu (bkz. alns_v29.py: boş
seçimde artık durmuyor). Biten koşumlar atlanır; yarıda kalırsa aynı komutla
devam edilir.

  python alns_tohum.py            # koşumlar + özet
  python alns_tohum.py --ozet     # yalnızca özet tabloyu yeniden üret

Özet: sonuclar/alns_tohum_ozeti.csv
================================================================================
"""
import os
import subprocess
import sys

GUNLER = [("2017-09-02", "normal"), ("2023-07-14", "yuksek"), ("2019-07-01", "kritik")]
KOLLAR = ["B", "C"]
TOHUMLAR = [1, 7]
KLASOR = os.path.join("sonuclar", "44hex")


def plan():
    p = []
    for tarih, sinif in GUNLER:
        for kol in KOLLAR:
            tohumlar = ([42] if sinif == "kritik" else []) + TOHUMLAR
            for s in tohumlar:
                p.append((kol, tarih, sinif, s))
    return p


def _oku(d):
    try:
        with open(os.path.join(d, "alns_ozet.txt"), encoding="utf-8") as f:
            v = dict(l.strip().split("=", 1) for l in f if "=" in l)
        return float(v["kural_gecikme"]), float(v["alns_gecikme"]), int(v["iterasyon"])
    except Exception:
        return None


def ozet():
    import pandas as pd
    satir = []
    for tarih, sinif in GUNLER:
        for kol in KOLLAR:
            temel = f"kol{kol}_{tarih}_uc6_ilk_alns"
            adaylar = [("42 (eski)", temel), ("42", temel + "_s42")] + \
                      [(str(s), f"{temel}_s{s}") for s in TOHUMLAR]
            for tohum, et in adaylar:
                r = _oku(os.path.join(KLASOR, et))
                if r:
                    satir.append(dict(gun=sinif, tarih=tarih, kol=kol, tohum=tohum,
                                      kural_gecikme=r[0], alns_gecikme=r[1], iterasyon=r[2]))
    df = pd.DataFrame(satir)
    yol = os.path.join("sonuclar", "alns_tohum_ozeti.csv")
    df.to_csv(yol, index=False, encoding="utf-8")
    print(df.to_string(index=False))
    print(f"\nÖzet -> {yol}")


if __name__ == "__main__":
    if "--ozet" not in sys.argv:
        p = plan()
        for n, (kol, tarih, sinif, s) in enumerate(p, 1):
            print(f"\n======== {n}/{len(p)}  Kol {kol} {tarih} ({sinif}) tohum {s} ========", flush=True)
            subprocess.run([sys.executable, "alns_v29.py", "44", kol, tarih, "--tohum", str(s)])
    ozet()
