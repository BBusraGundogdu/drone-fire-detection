# -*- coding: utf-8 -*-
"""
================================================================================
UC_KOSUM.PY  --  [V28] Uç maliyetli (terminal cost) model koşumları (44 hücre)
================================================================================
Uç maliyet: blok sonunda her hücrenin ziyaretsiz kalma süresi, bir sonraki
uçuşa açık bloğun sınırını aşıyorsa ceza yazılır (ktsdp_v27.py: UC_MALIYET,
UC_AGIRLIK). Blok uzunluğu ve diğer kısıtlar değişmez. Temel model
sonuçları (kolA, kolB_<tarih>, kolC_<tarih>) karşılaştırma için kalır.

İki aşama:

  python uc_kosum.py --deneme          # ÖNCE: çözmeden kontrol

  python uc_kosum.py secim             # 1. AŞAMA: ağırlık seçimi (~4 saat)
      Kol B, normal + yüksek gün, UC_AGIRLIK = 2 / 6 / 12  -> 6 koşum
      Temel model koşumları (ağırlık 0) tabloya "ONCEDEN" olarak eklenir.
      Özet: uc_secim_ozeti.csv

  python uc_kosum.py tam 6             # 2. AŞAMA: seçilen ağırlıkla (~7 saat)
      Kol A + 4 gün x Kol B/C = 9 koşum (1. aşamada yapılanlar atlanır)
      Özet: uc_tam_ozeti.csv

Sonuçlar: sonuclar/44hex/<etiket>_uc<ağırlık>/  (ör. kolB_2017-09-02_uc6)
================================================================================
"""
import os
import sys

import kol_bc_kosum as KB

AGIRLIKLAR = [2.0, 6.0, 12.0]
SECIM_GUNLERI = [("2017-09-02", "normal"), ("2023-07-14", "yuksek")]


def _uc(a):
    return {"UC_MALIYET": True, "UC_AGIRLIK": float(a)}


def secim_plani():
    plan = []
    for tarih, sinif in SECIM_GUNLERI:
        plan.append((tarih, sinif, "B", None))               # temel model (var)
        for a in AGIRLIKLAR:
            plan.append((tarih, sinif, "B", None, _uc(a)))
    return plan


def tam_plani(a):
    plan = [(KB.GUNLER[0][0], "-", "A", None, _uc(a))]       # Kol A (havasız)
    for tarih, sinif in KB.GUNLER:
        for kol in KB.KOLLAR:
            plan.append((tarih, sinif, kol, None, _uc(a)))
    return plan


def _kullanim():
    print(__doc__)
    sys.exit(1)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--deneme" in sys.argv:
        plan = tam_plani(float(args[1])) if args[:1] == ["tam"] and len(args) > 1 \
            else secim_plani()
        KB.deneme(plan, betik="uc_kosum.py secim")
    elif args[:1] == ["secim"]:
        KB.calistir(secim_plani(), os.path.join(KB.KLASOR, "uc_secim_ozeti.csv"),
                    baslik="UÇ MALİYET -- AĞIRLIK SEÇİMİ")
    elif args[:1] == ["tam"] and len(args) > 1:
        a = float(args[1])
        KB.calistir(tam_plani(a), os.path.join(KB.KLASOR, "uc_tam_ozeti.csv"),
                    baslik=f"UÇ MALİYET -- TAM KOŞUM (ağırlık {a:g})")
    else:
        _kullanim()
