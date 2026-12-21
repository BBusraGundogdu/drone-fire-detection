# -*- coding: utf-8 -*-
"""
================================================================================
OLCEK_KOSUM.PY  --  110 (ve sonra 340) hücrede uç maliyetli model koşumları
================================================================================
44 hücrede seçilen model: uç maliyet AÇIK, ağırlık 6 (V28). Burada aynı model
110 hücre / 9 dron (3-3-3) ile koşulur. Blok başına süre sınırı 110'da 600 s.

  python olcek_kosum.py 44 hepsi       # 44 hücre, 7 dron, aynı model (V29) (~5.5 saat)
  python olcek_kosum.py 110 --deneme   # ÖNCE: çözmeden kontrol (9 satır)
  python olcek_kosum.py 110 A          # Kol A                  (~2 saat)
  python olcek_kosum.py 110 B          # Kol B, 4 gün           (~7 saat)
  python olcek_kosum.py 110 C          # Kol C, 4 gün           (~7 saat)
  python olcek_kosum.py 110 hepsi      # A + B + C, 9 koşum     (~16 saat)

Sadece basit kural (Gurobi iyileştirmesi yok, birkaç dakika):
  python olcek_kosum.py 44 hepsi --kural
  python olcek_kosum.py 110 hepsi --dron 15 --kural

Filo büyüklüğü (dron sayısı) denemesi -- dronlar 3 istasyona eşit dağıtılır:
  python olcek_kosum.py 110 A --dron 12   -> sonuclar/110hex/kolA_uc6_d12
  python olcek_kosum.py 110 filo          # Kol A, 12 ve 15 dron  (~5 saat)

Sonuçlar: sonuclar/110hex/<etiket>_uc6/   Özet: ozet_110_<parça>.csv
Biten koşumlar atlanır; yarıda kalırsa aynı komutla devam edilir.
================================================================================
"""
import os
import sys

UC_AGIRLIK = 6.0
FILO = [12, 15]          # "filo" parçasında denenecek dron sayıları


def dron_dagilimi(n):
    """n dronu S1, S2, S3'e sırayla (eşit) dağıtır: 12 -> 4-4-4."""
    ist = ["S1", "S2", "S3"]
    sirali = sorted((ist[i % 3] for i in range(n)), key=ist.index)
    return {f"D{i + 1}": s for i, s in enumerate(sirali)}


def _dron_arg():
    if "--dron" in sys.argv:
        i = sys.argv.index("--dron")
        return int(sys.argv[i + 1])
    return None

if __name__ == "__main__":
    n_dron = _dron_arg()
    args = [a for a in sys.argv[1:] if not a.startswith("--")
            and not (n_dron is not None and a == str(n_dron))]
    if not args or args[0] not in ("44", "110", "340"):
        print(__doc__)
        sys.exit(1)
    olcek = args[0]
    parca = args[1].upper() if len(args) > 1 else "HEPSI"
    if parca not in ("A", "B", "C", "HEPSI", "FILO"):
        print(__doc__)
        sys.exit(1)

    os.environ["KTSDP_OLCEK"] = olcek      # ktsdp_v27 import edilmeden ÖNCE
    import kol_bc_kosum as KB              # noqa: E402

    uc = {"UC_MALIYET": True, "UC_AGIRLIK": UC_AGIRLIK}
    if "--kural" in sys.argv:                 # [V29] yalnizca baslangic plani
        uc["SADECE_KURAL"] = True
    if n_dron is not None:
        uc["DRONES_HOME"] = dron_dagilimi(n_dron)
    plan = []
    if parca == "FILO":
        for n in FILO:
            plan.append((KB.GUNLER[0][0], "-", "A", None,
                         dict(uc, DRONES_HOME=dron_dagilimi(n))))
    if parca in ("A", "HEPSI"):
        plan.append((KB.GUNLER[0][0], "-", "A", None, uc))
    for kol in ("B", "C"):
        if parca in (kol, "HEPSI"):
            plan += [(t, s, kol, None, uc) for t, s in KB.GUNLER]

    nd = n_dron if n_dron is not None else (
        "/".join(map(str, FILO)) if parca == "FILO" else len(KB.K.Config.DRONES_HOME))
    print(f" Ölçek: {KB.K.HEX_SCALE} hücre | dron: {nd} | "
          f"blok süre sınırı: {KB.K.Config.TIME_LIMIT_PER_BLOCK} s | uç maliyet ağırlığı: {UC_AGIRLIK:g}")
    if "--deneme" in sys.argv:
        KB.deneme(plan, betik=f"olcek_kosum.py {olcek} {parca if parca != 'HEPSI' else 'hepsi'}")
    else:
        ek = f"_d{n_dron}" if n_dron is not None else ""
        if "--kural" in sys.argv:
            ek += "_kural"
        KB.calistir(plan, os.path.join(KB.KLASOR, f"ozet_{olcek}_{parca.lower()}{ek}.csv"),
                    baslik=f"{olcek} HÜCRE -- {parca}")
