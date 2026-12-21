# -*- coding: utf-8 -*-
"""
================================================================================
CONVERT_110HEX_TO_AGGREGATE.PY
================================================================================
Amac:
  110 hex N_d=9 MILP baseline CSV'lerini (V19 ciktisi) ALNS'in beklediği 
  aggregate formatina cevirir.
  
Girdi  : sonuclar/110hex/<etiket>/ (ktsdp_v27, HEX_SCALE="110" ciktisi)
         blok_ozet.csv, hareketler.csv, denetimler.csv, hex_ziyaret_ozet.csv
         
Cikti  : sonuclar/110hex_aggregate/<etiket>/aggregate_hareketler.csv  
                          aggregate_denetimler.csv
                          aggregate_hex_ziyaret.csv
                          aggregate_blok_ozet.csv

Dronut atamasi (orijinal MILP baseline'dan):
  D1, D2, D3 -> S1 home
  D4, D5, D6 -> S2 home
  D7, D8, D9 -> S3 home

Zone-Locked mantigi:
  Her drone'un home istasyonu, hangi hex'leri ziyaret ettigine bakilarak 
  belirlenir. ALNS bunu kullanacak.
================================================================================
"""

import os
import sys
import pandas as pd
import math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import proje_ayarlari as PA  # noqa: E402


# ==============================================================================
# YAPILANDIRMA
# ==============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# [V27] Etiket (kol/gun) komut satirindan:  python convert_110hex_to_aggregate.py kolA
ETIKET = sys.argv[1] if len(sys.argv) > 1 else PA.VARSAYILAN_ETIKET
INPUT_DIR = PA.ktsdp_result_dir("110", ETIKET)
OUTPUT_DIR = PA.agg110_dir(ETIKET)
HEX_CSV_110 = PA.RISK_CSV["110"]

# [V27] Istasyonlar ve dron atamasi proje_ayarlari.py'den (ktsdp_v27 ile ayni)
STATIONS = {sid: dict(c) for sid, c in PA.STATION_COORDS.items()}
DRONE_HOMES = dict(PA.DRONES_HOME["110"])


# ==============================================================================
# YARDIMCI: hex zone tespiti (Voronoi)
# ==============================================================================
def assign_hex_to_station(hex_lat, hex_lon, stations, m_per_lon):
    """Bir hex'i en yakin istasyona ata."""
    best_s, best_d = None, float('inf')
    for sid, st in stations.items():
        dlat = (hex_lat - st["lat"]) * 111_000
        dlon = (hex_lon - st["lon"]) * m_per_lon
        d = math.hypot(dlat, dlon)
        if d < best_d:
            best_d = d
            best_s = sid
    return best_s


# ==============================================================================
# 110 HEX'I AGGREGATE FORMATINA CEVIR
# ==============================================================================
def convert_to_aggregate(input_dir, output_dir, hex_csv_path=None):
    """
    V19 cikti CSV'lerini aggregate formatina cevir.
    
    Eklenen tek yenlik: "zone" kolonu.
    Her hex en yakin istasyona atanir (Voronoi).
    Her drone'un home istasyonu DRONE_HOMES'tan alinir.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # CSV'leri oku
    har = pd.read_csv(os.path.join(input_dir, "hareketler.csv"))
    den = pd.read_csv(os.path.join(input_dir, "denetimler.csv"))
    hex_z = pd.read_csv(os.path.join(input_dir, "hex_ziyaret_ozet.csv"))
    blok = pd.read_csv(os.path.join(input_dir, "blok_ozet.csv"))
    
    print(f"[1/4] CSV'ler okundu:")
    print(f"      Hareketler: {len(har)} satir")
    print(f"      Denetimler: {len(den)} satir")
    print(f"      Hex ziyaret: {len(hex_z)} satir")
    print(f"      Blok ozet: {len(blok)} satir")
    
    # Hex koordinatlari icin Altigen CSV gerekli (Voronoi atamasi icin)
    if hex_csv_path is None:
        hex_csv_path = HEX_CSV_110
    
    if os.path.exists(hex_csv_path):
        hex_main = pd.read_csv(hex_csv_path)
        hex_main.columns = hex_main.columns.str.strip().str.replace("\ufeff", "")
        lat_ref = hex_main["Latitude"].mean()
        m_per_lon = 111_000 * math.cos(math.radians(lat_ref))
        
        hex_to_zone = {}
        for _, row in hex_main.iterrows():
            hid = f"H{int(row['id'])}"
            zone = assign_hex_to_station(row["Latitude"], row["Longitude"], 
                                          STATIONS, m_per_lon)
            hex_to_zone[hid] = zone
        
        print(f"\n[2/4] Hex -> zone atamasi (Voronoi):")
        zone_counts = {}
        for h in hex_z["hex"]:
            z = hex_to_zone.get(h, "?")
            zone_counts[z] = zone_counts.get(z, 0) + 1
        for z, c in sorted(zone_counts.items()):
            print(f"      {z}: {c} hex")
    else:
        print(f"\n[2/4] HEX CSV BULUNAMADI: {hex_csv_path}")
        print(f"      Drone home'a gore basit atama yapilacak.")
        hex_to_zone = None
    
    # Aggregate hareketler: zone kolonu ekle
    har_agg = har.copy()
    har_agg["zone"] = har_agg["dron"].map(DRONE_HOMES)
    # Kolon sirasi: zone once
    har_agg = har_agg[["zone", "dron", "blok", "t_dilim_blok_ici", 
                       "t_dakika_global", "kaynak", "hedef"]]
    har_agg.to_csv(os.path.join(output_dir, "aggregate_hareketler.csv"), 
                    index=False)
    print(f"\n[3/4] aggregate_hareketler.csv yazildi: {len(har_agg)} satir")
    
    # Aggregate denetimler: zone kolonu ekle
    den_agg = den.copy()
    den_agg["zone"] = den_agg["dron"].map(DRONE_HOMES)
    den_agg = den_agg[["zone", "dron", "blok", "t_dilim_blok_ici", 
                       "t_dakika_global", "hex", "risk", "max_interval_dk"]]
    den_agg.to_csv(os.path.join(output_dir, "aggregate_denetimler.csv"), 
                    index=False)
    print(f"      aggregate_denetimler.csv yazildi: {len(den_agg)} satir")
    
    # Aggregate hex_ziyaret: zone kolonu ekle (Voronoi'den)
    hex_agg = hex_z.copy()
    if hex_to_zone:
        hex_agg["zone"] = hex_agg["hex"].map(hex_to_zone).fillna("S1")
    else:
        hex_agg["zone"] = "S1"  # fallback
    hex_agg = hex_agg[["zone"] + [c for c in hex_agg.columns if c != "zone"]]
    hex_agg.to_csv(os.path.join(output_dir, "aggregate_hex_ziyaret.csv"), 
                    index=False)
    print(f"      aggregate_hex_ziyaret.csv yazildi: {len(hex_agg)} satir")
    
    # Aggregate blok_ozet: zone kolonu ekle (110 hex tek koşum, zone="ALL")
    blok_agg = blok.copy()
    blok_agg["zone"] = "ALL"  # 110 hex tek bütün koşum
    cols = ["zone", "blok", "saat_baslangic", "saat_bitis", "obj", "gap_pct", 
            "runtime_s", "hareket_say", "denetim_say", "sarj_say",
            "toplam_slack_dk", "risk_agirlikli_slack", "ziyaret_odulu"]
    # peak kolonlari da ekle
    for s in ["S1", "S2", "S3"]:
        if f"peak_{s}" in blok_agg.columns:
            cols.append(f"peak_{s}")
    blok_agg = blok_agg[cols]
    blok_agg.to_csv(os.path.join(output_dir, "aggregate_blok_ozet.csv"), 
                     index=False)
    print(f"      aggregate_blok_ozet.csv yazildi: {len(blok_agg)} satir")
    
    print(f"\n[4/4] Aggregate dizini: {output_dir}")


# ==============================================================================
# 110 HEX ZONE CSV'LERINI URET
# ==============================================================================
def create_zone_csvs(output_dir, hex_csv_path=None):
    """
    ALNS warm_start, her zone icin ayri CSV bekliyor (340hex_S1_zone.csv vs).
    110 hex icin de bu CSV'leri uretelim, Voronoi tabanli.
    
    Ayrica 110 hex'in BOLGEYI SEC (D1-D3 S1, D4-D6 S2, D7-D9 S3 dagilimi).
    """
    if hex_csv_path is None:
        hex_csv_path = HEX_CSV_110
    
    # 110 hex'in ID listesini al
    hex_z = pd.read_csv(os.path.join(output_dir, "aggregate_hex_ziyaret.csv"))
    hex_ids_110 = set(hex_z["hex"].str.replace("H", "").astype(int))
    
    # Master CSV
    hex_main = pd.read_csv(hex_csv_path)
    hex_main.columns = hex_main.columns.str.strip().str.replace("\ufeff", "")
    # Sadece 110 hex'i filtrele
    hex_main_110 = hex_main[hex_main["id"].isin(hex_ids_110)].copy()
    
    # Voronoi
    lat_ref = hex_main_110["Latitude"].mean()
    m_per_lon = 111_000 * math.cos(math.radians(lat_ref))
    
    for z in ["S1", "S2", "S3"]:
        zone_hex = []
        for _, row in hex_main_110.iterrows():
            zone = assign_hex_to_station(row["Latitude"], row["Longitude"],
                                          STATIONS, m_per_lon)
            if zone == z:
                zone_hex.append(row)
        if zone_hex:
            zone_df = pd.DataFrame(zone_hex)
            zone_df["zone"] = z
            # Hex sayisi
            zpath = os.path.join(output_dir, f"110hex_{z}_zone.csv")
            zone_df.to_csv(zpath, index=False)
            print(f"  110hex_{z}_zone.csv: {len(zone_df)} hex")


# ==============================================================================
# ANA
# ==============================================================================
def main():
    print("="*70)
    print(" 110 HEX BASELINE -> AGGREGATE DONUSUMU")
    print("="*70)
    print(f"  Girdi : {INPUT_DIR}")
    print(f"  Cikti : {OUTPUT_DIR}")
    print()
    
    if not os.path.exists(INPUT_DIR):
        print(f"[HATA] Girdi dizini bulunamadi: {INPUT_DIR}")
        print(f"       Once ktsdp_v27.py'yi HEX_SCALE='110' ve ayni kol ile kosturun.")
        return
    
    convert_to_aggregate(INPUT_DIR, OUTPUT_DIR)
    
    print(f"\n[ZONE CSV'LERI URETILIYOR]")
    create_zone_csvs(OUTPUT_DIR)
    
    print(f"\n" + "="*70)
    print(f" DONUSUM TAMAMLANDI")
    print(f"="*70)
    print(f"\n Sonraki adim: alns_main_110hex.py ile ALNS ko\u015fumu")


if __name__ == "__main__":
    main()
