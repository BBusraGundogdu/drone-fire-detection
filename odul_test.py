# -*- coding: utf-8 -*-
"""
================================================================================
ODUL_TEST.PY  --  [V29] "ilk ziyaret ödülü" testi
================================================================================
Ödül artık her hücrenin blok içindeki İLK ziyaretine veriliyor (ktsdp_v27.py:
ZIYARET_ODULU = "ilk"). Aynı günler eski ödülle (V28) zaten koşuldu; burada
yalnızca yeni ödülle koşulur ve sonuç klasörüne "_ilk" eklenir.

  python odul_test.py 44     # 44 hücre, 7 dron: Kol B normal + yüksek  (~1.5 saat)
  python odul_test.py 110    # 110 hücre, 15 dron: Kol B normal        (~2 saat)
  (--deneme ekleyince çözmeden kontrol eder)

Karşılaştırma (eski ödül, V28):
  44 : sonuclar/44hex/kolB_2017-09-02_uc6, kolB_2023-07-14_uc6
  110: sonuclar/110hex/kolB_2017-09-02_uc6_d15
Özet: odul_test_<ölçek>.csv
================================================================================
"""
import os
import sys

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args or args[0] not in ("44", "110"):
        print(__doc__)
        sys.exit(1)
    olcek = args[0]
    os.environ["KTSDP_OLCEK"] = olcek          # ktsdp_v27 import edilmeden ÖNCE
    import kol_bc_kosum as KB                  # noqa: E402
    from olcek_kosum import dron_dagilimi      # noqa: E402

    ayar = {"UC_MALIYET": True, "UC_AGIRLIK": 6.0, "ZIYARET_ODULU": "ilk"}
    if olcek == "44":
        plan = [("2017-09-02", "normal", "B", None, ayar),
                ("2023-07-14", "yuksek", "B", None, ayar)]
    else:
        plan = [("2017-09-02", "normal", "B", None,
                 dict(ayar, DRONES_HOME=dron_dagilimi(15)))]

    print(f" Ölçek: {KB.K.HEX_SCALE} hücre | ödül: ilk ziyaret (V29) | uç maliyet: 6")
    if "--deneme" in sys.argv:
        KB.deneme(plan, betik=f"odul_test.py {olcek}")
    else:
        KB.calistir(plan, os.path.join(KB.KLASOR, f"odul_test_{olcek}.csv"),
                    baslik=f"İLK ZİYARET ÖDÜLÜ TESTİ -- {olcek} hücre")
