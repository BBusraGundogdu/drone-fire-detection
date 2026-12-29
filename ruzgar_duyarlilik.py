# -*- coding: utf-8 -*-
"""
================================================================================
RUZGAR_DUYARLILIK.PY  --  Uçuş yasağı rüzgâr eşiği duyarlılık analizi (44 hücre)
================================================================================
Uçuş yasağı kuralı: 100 m rüzgârının blok içindeki maksimumu > eşik ise uçuş yok.
Varsayılan eşik 10 m/s. Burada aynı günler 9.25 m/s (temkinli senaryo) ve
12 m/s (DJI M30T üretici değeri) ile yeniden çözülür. Yalnızca Kol B.

10 m/s koşumları (kolB_<tarih>) zaten var: atlanır ama özet tabloya girer,
böylece tablo üç eşiği yan yana gösterir.

  python ruzgar_duyarlilik.py --deneme   # ÖNCE: çözmeden kontrol
  python ruzgar_duyarlilik.py            # 5 yeni koşum (~2-2.5 saat)
  python ruzgar_duyarlilik.py --kural    # [V29] yalnızca basit kural, 8 koşum
                                         # (birkaç dakika; çözücüden bağımsız)

Sonuçlar: sonuclar/44hex/kolB_<tarih>_w9.25, kolB_<tarih>_w12
          (--kural ile: kolB_<tarih>[_w..]_uc6_ilk_kural)
Özet    : ruzgar_ozeti.csv  (--kural ile: ruzgar_ozeti_kural.csv)
================================================================================
"""
import os
import sys

import kol_bc_kosum as KB

PLAN = [   # (tarih, sınıf, kol, eşik m/s; None = varsayılan 10)
    ("2019-07-01", "kritik", "B", 9.25),
    ("2019-07-01", "kritik", "B", None),
    ("2019-07-01", "kritik", "B", 12.0),
    ("2023-07-14", "yuksek", "B", 9.25),
    ("2023-07-14", "yuksek", "B", None),
    ("2023-07-14", "yuksek", "B", 12.0),
    ("2017-09-02", "normal", "B", 9.25),
    ("2017-09-02", "normal", "B", None),
    # 2017-09-02 @12 m/s = @10 m/s (uçuş yasağı yok) ve 2022-08-15 hiçbir
    # eşikte yasaklı blok içermiyor -> koşulmaz.
]
OZET_CSV = os.path.join(KB.KLASOR, "ruzgar_ozeti.csv")

if __name__ == "__main__":
    plan, ozet, baslik = PLAN, OZET_CSV, "RÜZGÂR EŞİĞİ DUYARLILIĞI"
    if "--kural" in sys.argv:                 # [V29] yalnizca basit kural
        ayar = {"UC_MALIYET": True, "UC_AGIRLIK": 6.0, "SADECE_KURAL": True}
        plan = [(t, s, k, w, ayar) for (t, s, k, w) in PLAN]
        ozet = os.path.join(KB.KLASOR, "ruzgar_ozeti_kural.csv")
        baslik += " -- BASİT KURAL"
    if "--deneme" in sys.argv:
        KB.deneme(plan, betik="ruzgar_duyarlilik.py")
    else:
        KB.calistir(plan, ozet, baslik=baslik)
