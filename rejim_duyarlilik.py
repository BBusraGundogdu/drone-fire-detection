# -*- coding: utf-8 -*-
"""
================================================================================
REJIM_DUYARLILIK.PY  --  Tehlike rejimi çarpanlarının duyarlılık analizi (44 hücre)
================================================================================
Tehlike sınıfı, hücrenin izin verilen ziyaret aralığını bir çarpanla değiştirir.
Varsayılan (mevcut) set: düşük 1.6, normal 1.0, yüksek 0.7, kritik 0.5.
Burada iki alternatif set, yalnızca basit kuralla (çözücüden bağımsız) denenir:

  gevsek : düşük 1.3,  yüksek 0.85, kritik 0.75   (hava etkisi daha zayıf)
  siki   : düşük 2.0,  yüksek 0.55, kritik 0.35   (hava etkisi daha güçlü)

Normal, yüksek ve kritik günde, Kol B, 10 m/s -> 6 koşum (birkaç dakika).
Mevcut setin kural sonuçları (kolB_<tarih>_uc6_ilk_kural) özet tabloya da girer.

  python rejim_duyarlilik.py --deneme    # ÖNCE: çözmeden kontrol
  python rejim_duyarlilik.py             # 6 yeni koşum

Sonuçlar: sonuclar/44hex/kolB_<tarih>_r<set>_uc6_ilk_kural
Özet    : rejim_ozeti_kural.csv
================================================================================
"""
import os
import sys

import kol_bc_kosum as KB

SETLER = {
    "gevsek": {"dusuk": 1.3, "normal": 1.0, "yuksek": 0.85, "kritik": 0.75},
    "siki":   {"dusuk": 2.0, "normal": 1.0, "yuksek": 0.55, "kritik": 0.35},
}
GUNLER = [("2017-09-02", "normal"), ("2023-07-14", "yuksek"), ("2019-07-01", "kritik")]
TEMEL = {"UC_MALIYET": True, "UC_AGIRLIK": 6.0, "SADECE_KURAL": True}

PLAN = []
for tarih, sinif in GUNLER:
    PLAN.append((tarih, sinif, "B", None, dict(TEMEL)))              # mevcut set
    for ad, k in SETLER.items():
        PLAN.append((tarih, sinif, "B", None, dict(TEMEL, REJIM_K=k, REJIM_ADI=ad)))

OZET_CSV = os.path.join(KB.KLASOR, "rejim_ozeti_kural.csv")

if __name__ == "__main__":
    if "--deneme" in sys.argv:
        KB.deneme(PLAN, betik="rejim_duyarlilik.py")
    else:
        KB.calistir(PLAN, OZET_CSV, baslik="REJİM ÇARPANI DUYARLILIĞI -- BASİT KURAL")
