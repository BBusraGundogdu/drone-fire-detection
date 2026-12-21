# -*- coding: utf-8 -*-
"""
================================================================================
HAVA_HAZIRLA.PY  --  Gercek hava verisi, yerel FWI esikleri, gun secimi
================================================================================
Kendi bilgisayarinizda BIR KEZ calistirin (internet gerekir):

    python hava_hazirla.py                  # 2015-2025, Haziran-Eylul
    python hava_hazirla.py --bas 2010-01-01 --bit 2025-12-31 --aylar 5 6 7 8 9 10
    python hava_hazirla.py --yangin yanginlar.csv   # + gecmis yanginlarla dogrulama

Ne yapar
  1) Open-Meteo arsivinden (ERA5) Seferihisar saatlik verisini indirir
     -> seferihisar_hava.csv   (zaten varsa tekrar indirmez; --yeniden ile zorla)
  2) Sezon aylarindaki tum gunlerin 12 blogu icin FWI hesaplar
  3) Blok FWI dagiliminin p50/p75/p90 yuzdeliklerini yerel esik olarak yazar
     -> fwi_esikleri_seferihisar.csv  (weather.py bunu otomatik okur)
  4) Her tehlike sinifindan temsilci gercek gunler secer
     -> secilen_gunler.csv, gunluk_tehlike.csv
  5) Rapor icin ozet: EFFIS ile karsilastirma, tehlike-ucus yasagi cakismasi
  6) (--yangin verilirse) gecmis yangin gunlerinin tehlike siniflarina
     dagilimi -> yangin_dogrulama.csv   (esiklerin dogrulamasi)
     CSV: 'tarih' (YYYY-AA-GG) sutunu ya da NASA FIRMS 'acq_date'; pilot
     alana/ilceye gore onceden filtrelenmis olmali.

Sonra ktsdp_v27.py icinde:
    WEATHER_MODE = "csv"
    WEATHER_DATE = "<secilen_gunler.csv'den bir tarih>"
================================================================================
"""

import argparse
import os
import time

import pandas as pd

import weather as wx

KLASOR = os.path.dirname(os.path.abspath(__file__))


def indir(bas, bit, yol):
    """Yillara bolerek indirir (uzun istekler zaman asimina ugramasin)."""
    wcfg = wx.WeatherConfig()
    parcalar = []
    for yil in range(int(bas[:4]), int(bit[:4]) + 1):
        b = max(bas, f"{yil}-01-01")
        e = min(bit, f"{yil}-12-31")
        print(f"  indiriliyor: {b} -> {e}")
        for deneme in range(3):
            try:
                parcalar.append(wx.fetch_openmeteo(wcfg.LAT, wcfg.LON, b, e))
                break
            except Exception as hata:            # ag hatasi -> bekle, tekrar dene
                print(f"    hata ({hata}); {5 * (deneme + 1)} sn sonra tekrar")
                time.sleep(5 * (deneme + 1))
        else:
            raise SystemExit("Indirme basarisiz. Internet baglantisini kontrol edin.")
        time.sleep(1)
    df = pd.concat(parcalar).drop_duplicates("time").sort_values("time")
    df.to_csv(yol, index=False)
    print(f"  -> {os.path.basename(yol)} ({len(df):,} saat)")
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bas", default="2015-01-01")
    ap.add_argument("--bit", default="2025-12-31")
    ap.add_argument("--aylar", type=int, nargs="+", default=[6, 7, 8, 9],
                    help="esik ve gun secimi icin sezon aylari")
    ap.add_argument("--gun-basina", type=int, default=3)
    ap.add_argument("--yeniden", action="store_true", help="CSV varsa da indir")
    ap.add_argument("--yangin", default=None,
                    help="gecmis yangin tarihleri CSV'si (OGM veya NASA FIRMS)")
    a = ap.parse_args()

    wcfg = wx.WeatherConfig()
    csv_yol = os.path.join(KLASOR, "seferihisar_hava.csv")

    print("=" * 78)
    print(" 1) VERI")
    print("=" * 78)
    if os.path.exists(csv_yol) and not a.yeniden:
        print(f"  {os.path.basename(csv_yol)} mevcut, indirme atlandi.")
        df = wx.load_hourly_csv(csv_yol)
    else:
        indir(a.bas, a.bit, csv_yol)
        df = wx.load_hourly_csv(csv_yol)
    print(f"  Aralik: {df['time'].min():%Y-%m-%d} -> {df['time'].max():%Y-%m-%d}")

    print("\n" + "=" * 78)
    print(f" 2) BLOK FWI  (sezon aylari: {a.aylar})")
    print("=" * 78)
    g = wx.season_block_fwi(df, aylar=tuple(a.aylar), wcfg=wcfg)
    print(f"  {g['tarih'].nunique()} gun x 12 blok = {len(g):,} blok")
    g.to_csv(os.path.join(KLASOR, "blok_fwi_sezon.csv"), index=False)

    print("\n" + "=" * 78)
    print(" 3) YEREL ESIKLER")
    print("=" * 78)
    esik_df = wx.local_thresholds(g)
    esik_df.to_csv(wcfg.FWI_ESIK_DOSYASI, index=False)
    esik = tuple(esik_df["FWI"])
    print(f"  p50 (normal >=) : {esik[0]:6.1f}     EFFIS orta    >= 11.2")
    print(f"  p75 (yuksek >=) : {esik[1]:6.1f}     EFFIS yuksek  >= 21.3")
    print(f"  p90 (kritik >=) : {esik[2]:6.1f}     EFFIS cok yuk.>= 38.0")
    print(f"  -> {os.path.basename(wcfg.FWI_ESIK_DOSYASI)}")
    effis = tuple(wcfg.EFFIS_ESIKLERI)
    dag = pd.DataFrame({
        "yerel": g["FWI_blok"].apply(lambda v: wx.fwi_class(v, esik)).value_counts(normalize=True),
        "EFFIS": g["FWI_blok"].apply(lambda v: wx.fwi_class(v, effis)).value_counts(normalize=True),
    }).reindex(["dusuk", "normal", "yuksek", "kritik"]).fillna(0) * 100
    print("\n  Bloklarin rejim dagilimi (%):")
    print(dag.round(1).to_string())

    print("\n" + "=" * 78)
    print(" 4) GUN SECIMI")
    print("=" * 78)
    gun, sec, gun_esik = wx.select_days(g, gun_basina=a.gun_basina, wcfg=wcfg)
    gun.to_csv(os.path.join(KLASOR, "gunluk_tehlike.csv"), index=False)
    sec.to_csv(os.path.join(KLASOR, "secilen_gunler.csv"), index=False)
    print(f"  Gun esikleri (gunluk medyan blok FWI): "
          f"{gun_esik[0]:.1f} / {gun_esik[1]:.1f} / {gun_esik[2]:.1f}")
    tablo = sec[["tarih", "sinif", "FWI_medyan", "FWI_maks", "ucus_disi_blok", "W_maks"]].copy()
    tablo["tarih"] = pd.to_datetime(tablo["tarih"]).dt.strftime("%Y-%m-%d")
    print(tablo.round(1).to_string(index=False))
    print("  -> secilen_gunler.csv")

    print("\n" + "=" * 78)
    print(" 5) RAPOR ICIN: TEHLIKE x UCUS YASAGI")
    print("=" * 78)
    nofly = g["W_max"] > wcfg.W_NOFLY
    for s in ["dusuk", "normal", "yuksek", "kritik"]:
        m = g["FWI_blok"].apply(lambda v: wx.fwi_class(v, esik)) == s
        if m.any():
            print(f"  {s:7s}: bloklarin %{100 * nofly[m].mean():5.1f}'inde ucus yasak")
    print("  (Yuksek/kritik tehlikede ucus yasagi orani yuksekse: gozetim acigi.)")

    if a.yangin:
        print("\n" + "=" * 78)
        print(" 6) GECMIS YANGINLARLA DOGRULAMA")
        print("=" * 78)
        dog = wx.fire_validation(gun, a.yangin)
        print(f"  {dog.attrs['n_yangin_gunu']} yangin gunu; "
              f"{dog.attrs['n_eslesen']} tanesi veri donemi ve sezon aylari icinde.")
        print(dog.round(2).to_string(index=False))
        print("  oran > 1: o sinifta yangin, sinifin gun payindan sik gorulmus.")
        print("  Esikler isabetliyse yuksek/kritik siniflarda oran belirgin > 1 olmali.")
        dog.to_csv(os.path.join(KLASOR, "yangin_dogrulama.csv"), index=False)
        print("  -> yangin_dogrulama.csv")

    print("\n  Siradaki adim -> ktsdp_v27.py:")
    print('    WEATHER_MODE = "csv"')
    print(f'    WEATHER_DATE = "{pd.Timestamp(sec["tarih"].iloc[0]):%Y-%m-%d}"   # ornek')
    print("=" * 78)


if __name__ == "__main__":
    main()
