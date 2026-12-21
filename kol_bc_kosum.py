# -*- coding: utf-8 -*-
"""
================================================================================
KOL_BC_KOSUM.PY  --  Kol B ve Kol C koşumlarını sırayla çalıştırır (44 hücre)
================================================================================
4 gerçek gün x 2 kol = 8 koşum. Her koşum ktsdp_v27.py'nin kendi ayarlarıyla
(SOLVER, süre limiti, gap) çalışır; bu betik yalnızca KOL, gün ve sıcak
başlangıcı belirler. Sonuçlar sonuclar/44hex/<etiket>/ altına yazılır
(kolB_2022-08-15, kolC_2022-08-15, ...).

  python kol_bc_kosum.py --deneme   # ÖNCE: çözmeden kontrol (1 dk). Tarihler,
                                    # hava verisi ve FWI eşikleri yerinde mi?
  python kol_bc_kosum.py            # 8 koşum (Gurobi ile ~5-6 saat)

Özellikler
  - Bir koşum hata verirse sonraki koşumlara geçer.
  - 12 bloğu da biten koşumu ATLAR; eksik kalanı baştan koşar -> yarıda kalırsa aynı komutla
    kaldığı yerden devam eder. Bir koşumu yeniden yapmak için klasörünü silin.
  - Sonunda özet tablo: ekrana ve kosum_ozeti.csv dosyasına.

Gerekli dosyalar (ktsdp_v27.py ile aynı klasörde):
  seferihisar_hava.csv, fwi_esikleri_seferihisar.csv  (hava_hazirla.py üretir)
================================================================================
"""

import os
import sys
import time
import traceback

import pandas as pd

import ktsdp_v27 as K
import weather as wx

# ------------------------------------------------------------------------------
# AYARLAR
# ------------------------------------------------------------------------------
GUNLER = [                       # secilen_gunler.csv'den (tehlike sınıfı başına)
    ("2022-08-15", "dusuk"),
    ("2017-09-02", "normal"),
    ("2023-07-14", "yuksek"),
    ("2019-07-01", "kritik"),
]
KOLLAR = ["B", "C"]
WARM_START = True                # Kol A'da en iyi sonuç: Gurobi + sıcak başlangıç

KLASOR = os.path.dirname(os.path.abspath(__file__))
OZET_CSV = os.path.join(KLASOR, "kosum_ozeti.csv")


def _cfg(kol, tarih, w=None, ayar=None):
    cfg = K.Config()
    cfg.KOL = kol
    cfg.WEATHER_MODE = "csv"
    cfg.WEATHER_DATE = tarih
    cfg.WARM_START = WARM_START
    cfg.W_NOFLY = w                  # None -> varsayılan uçuş yasağı eşiği (10 m/s)
    for k, v in (ayar or {}).items():    # ek ayarlar (örn. UC_MALIYET, UC_AGIRLIK)
        setattr(cfg, k, v)
    return cfg


def _ac(item):
    """Plan öğesi: (tarih, sınıf, kol, w) ya da (tarih, sınıf, kol, w, {ayar})."""
    tarih, sinif, kol, w = item[:4]
    return tarih, sinif, kol, w, (item[4] if len(item) > 4 else None)


def _varsayilan_plan():
    return [(t, s, k, None) for t, s in GUNLER for k in KOLLAR]


def _hazirlik_kontrol():
    eksik = [f for f in ("seferihisar_hava.csv", "fwi_esikleri_seferihisar.csv")
             if not os.path.exists(os.path.join(KLASOR, f))]
    if eksik:
        print("[EKSIK DOSYA] " + ", ".join(eksik))
        print("  Bu dosyaları hava_hazirla.py'yi çalıştırdığınız klasörden buraya")
        print("  kopyalayın (ya da bu klasörde: python hava_hazirla.py).")
        sys.exit(1)


class _Tee:
    """Ekrana yazılanı aynı anda kosum_log.txt'ye de yazar."""
    def __init__(self, *akislar):
        self.akislar = akislar

    def write(self, x):
        for a in self.akislar:
            try:
                a.write(x)
            except Exception:
                pass

    def flush(self):
        for a in self.akislar:
            try:
                a.flush()
            except Exception:
                pass


def _blok_sayisi(out_dir):
    """Klasördeki blok_ozet.csv'de kaç blok var (yoksa 0)."""
    p = os.path.join(out_dir, "blok_ozet.csv")
    try:
        return len(pd.read_csv(p))
    except Exception:
        return 0


def _ozet(out_dir, etiket, kol, tarih, sinif, sure_dk, durum, w=None, ayar=None):
    ayar = ayar or {}
    r = {"etiket": etiket, "kol": kol, "tarih": tarih, "sinif": sinif,
         "w_nofly": w if w is not None else wx.WeatherConfig.W_NOFLY,
         "uc_agirlik": ayar.get("UC_AGIRLIK", 0.0) if ayar.get("UC_MALIYET") else 0.0,
         "dron": len(ayar.get("DRONES_HOME", K.Config.DRONES_HOME)),
         "durum": durum, "sure_dk": round(sure_dk, 1)}
    try:
        b = pd.read_csv(os.path.join(out_dir, "blok_ozet.csv"))
        h = pd.read_csv(os.path.join(out_dir, "hex_ziyaret_ozet.csv"))
        r.update({
            "cozulen_blok": len(b),
            "ucus_disi_blok": int(b["ucus_yasak"].sum()),
            "toplam_amac": round(b["obj"].sum(), 0),
            "toplam_gecikme_dk": round(b["toplam_slack_dk"].sum(), 1),
            "risk_agir_gecikme": round(b["risk_agirlikli_slack"].sum(), 0),
            "ort_gecikme_dk_hex_dilim": round(
                b["toplam_slack_dk"].sum() / (len(h) * 12 * len(b)), 3) if len(b) else None,
            "ihlal_hex": int((h["ihlal"] == "VAR").sum()),
            "maks_hex_gecikme_dk": h["toplam_slack_dk"].max(),
            "ziyaret_edilen_hex": int((h["ziyaret_sayisi"] > 0).sum()),
            "ort_enerji_carpani": round(b["enerji_carpan"].mean(), 3),
        })
    except Exception as e:                       # çıktı yoksa yalnız durum yazılır
        r["not"] = f"ozet okunamadi: {e}"
    return r


def deneme(plan=None, betik="kol_bc_kosum.py"):
    """Çözmeden: her koşum için hava rejimi, uçuş yasağı ve enerji çarpanı."""
    _hazirlik_kontrol()
    plan = plan or _varsayilan_plan()
    print("=" * 78)
    print(" DENEME (çözüm yok) -- her koşumun hava kurulumu")
    print("=" * 78)
    for item in plan:
        tarih, sinif, kol, w, ayar = _ac(item)
        if True:
            cfg = _cfg(kol, tarih, w, ayar)
            K.apply_kol(cfg)
            cfg.OUTPUT_DIR = os.path.join(KLASOR, "sonuclar", "_deneme")
            coords, risks, hex_ids, *_ = K.load_data(cfg)
            base, *_ = K.compute_max_interval(risks, hex_ids, cfg)
            import io, contextlib
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    MI, REG, NOFLY, SCALE, et = K.setup_weather(cfg, hex_ids, base)
            except Exception as e:
                print(f"  {K.kol_etiketi(cfg):22s} [HATA] {e}")
                continue
            rej = pd.Series(list(REG.values())).value_counts().to_dict()
            print(f"  {K.kol_etiketi(cfg):22s} sinif={sinif:7s} rejimler={rej}  "
                  f"ucus_disi={sum(NOFLY.values())}/12  "
                  f"enerji_carpani={min(SCALE.values()):.2f}-{max(SCALE.values()):.2f}")
    print("=" * 78)
    print(f" Hepsi hatasız listelendiyse asıl koşum için: python {betik}")
    import shutil
    shutil.rmtree(os.path.join(KLASOR, "sonuclar", "_deneme"), ignore_errors=True)


def calistir(plan=None, ozet_csv=OZET_CSV, baslik="KOL B/C"):
    _hazirlik_kontrol()
    plan = plan or _varsayilan_plan()
    ozet = []
    t0 = time.time()
    print("=" * 78)
    print(f" {baslik} -- {len(plan)} koşum | çözücü: {K.Config.SOLVER} | "
          f"sıcak başlangıç: {WARM_START}")
    print(f" Başlangıç: {time.strftime('%d.%m.%Y %H:%M')}")
    print("=" * 78)

    for n, item in enumerate(plan, 1):
        tarih, sinif, kol, w, ayar = _ac(item)
        cfg = _cfg(kol, tarih, w, ayar)
        K.apply_kol(cfg)
        etiket = K.kol_etiketi(cfg)
        out_dir = os.path.join(cfg.OUTPUT_DIR, etiket)
        print(f"\n######## {n}/{len(plan)}  {etiket}  ({sinif})  "
              f"{time.strftime('%H:%M')} ########")
        mevcut = _blok_sayisi(out_dir)
        if mevcut >= cfg.N_BLOCKS:
            print("  Zaten var -> atlandı (yeniden için klasörü silin).")
            ozet.append(_ozet(out_dir, etiket, kol, tarih, sinif, 0.0, "ONCEDEN", w, ayar))
            continue
        if mevcut > 0:
            print(f"  Önceki koşum eksik ({mevcut}/{cfg.N_BLOCKS} blok) -> baştan koşuluyor.")
        ts = time.time()
        os.makedirs(out_dir, exist_ok=True)
        log = open(os.path.join(out_dir, "kosum_log.txt"), "w", encoding="utf-8")
        eski_out, eski_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = _Tee(eski_out, log), _Tee(eski_err, log)
        try:
            sonuc = K.main(cfg)
            durum = "TAMAM" if sonuc else "COZUM_YOK"
            if durum == "TAMAM" and _blok_sayisi(out_dir) < cfg.N_BLOCKS:
                durum = "EKSIK"
        except (SystemExit, KeyboardInterrupt):
            durum = "DURDU"
        except Exception:
            traceback.print_exc()
            durum = "HATA"
        finally:
            sys.stdout, sys.stderr = eski_out, eski_err
            log.close()
        ozet.append(_ozet(out_dir, etiket, kol, tarih, sinif,
                          (time.time() - ts) / 60.0, durum, w, ayar))
        pd.DataFrame(ozet).to_csv(ozet_csv, index=False, encoding="utf-8")
        if durum in ("HATA", "DURDU", "EKSIK"):
            print(f"  [UYARI] {etiket}: {durum}. Ayrıntı: {os.path.join(out_dir, 'kosum_log.txt')}")
            if durum == "DURDU":
                break

    df = pd.DataFrame(ozet)
    df.to_csv(ozet_csv, index=False, encoding="utf-8")
    print("\n" + "=" * 78)
    print(f" TÜM KOŞUMLAR BİTTİ -- {(time.time() - t0) / 3600:.1f} saat")
    print("=" * 78)
    cols = [c for c in ["etiket", "durum", "dron", "w_nofly", "uc_agirlik", "ucus_disi_blok", "toplam_gecikme_dk",
                        "risk_agir_gecikme", "ihlal_hex", "maks_hex_gecikme_dk",
                        "ort_enerji_carpani", "sure_dk"] if c in df.columns]
    print(df[cols].to_string(index=False))
    print(f"\n -> {ozet_csv}")


if __name__ == "__main__":
    if "--deneme" in sys.argv:
        deneme()
    else:
        calistir()
