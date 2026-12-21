# -*- coding: utf-8 -*-
"""
================================================================================
PARTITION_ZONES.PY  --  340 hex Voronoi partition + zone CSV + harita
================================================================================
Amac:
  Sezgisel matheuristic'in BIRINCI AŞAMASI olarak, 340 hex pilot alanini
  3 istasyon merkezli Voronoi bolgelerine ayirmak. Her hex, en yakin
  istasyona atanir. Cikti olarak (sonuclar/340hex_zones/ altina):
    1) 340hex_S1_zone.csv
    2) 340hex_S2_zone.csv
    3) 340hex_S3_zone.csv
    4) voronoi_partition.png  (savunma slaytlari icin)

  [V27 GUNCELLEME] Girdi artik duzeltilmis risk_340_yeni.csv; istasyonlar
  proje_ayarlari.py'deki YENI koordinatlar. (Eski surum hatali
  Altigen_Verileri_Duzenli.csv ve eski istasyonlari kullaniyordu; eski zone
  CSV'lerindeki risk degerleri duzeltme oncesi RISK_ESKI ile aynidir.)

Akademik gerekce:
  Cabreira et al. (2019) ve coverage path planning literaturunde standart
  bir decomposition adimi. Saf MILP'in 340 hex'te yetmedigi gosterildikten
  sonra, problemi cografi olarak parcalamak literaturde "spatial
  decomposition matheuristic" olarak gecer.

  Voronoi gerekceleri:
    a) Energy-feasible: tum hex'ler istasyon menzilinde (V19 STATION_LIMIT_PCT)
    b) Deterministik (k-means gibi rastgele baslangic yok, tekrar uretilebilir)
    c) Akademik defansif (Voronoi = klasik computational geometry)
================================================================================
"""

import math
import os
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# ==============================================================================
# YAPILANDIRMA
# ==============================================================================
import proje_ayarlari as PA

# [V27] Girdi, cikti klasoru ve istasyonlar proje_ayarlari.py'den
INPUT_CSV  = PA.RISK_CSV["340"]
OUTPUT_DIR = PA.ZONE_DIR
STATIONS   = PA.STATIONS

# Menzil kontrolu icin V19 parametreleri
V_CRUISE = 15.0            # m/s
D_FLIGHT = 2.0             # %/dk
STATION_LIMIT_PCT_340 = 2.5  # V19 _SCALE_SOLVER["340"]


# ==============================================================================
# YARDIMCI FONKSIYONLAR
# ==============================================================================
def euclidean_dist_m(lat1, lon1, lat2, lon2, m_per_lon):
    """Approx Euclidean distance in meters using local flat-earth projection."""
    dlat = (lat1 - lat2) * 111_000
    dlon = (lon1 - lon2) * m_per_lon
    return math.hypot(dlat, dlon)


def assign_voronoi(df, stations, m_per_lon):
    """Her hex'i en yakin istasyona atayan Voronoi partition."""
    df = df.copy()
    df["zone"] = None
    df["dist_to_station_m"] = 0.0

    for idx, row in df.iterrows():
        best_s, best_d = None, float("inf")
        for st in stations:
            d = euclidean_dist_m(row["Latitude"], row["Longitude"],
                                 st["lat"], st["lon"], m_per_lon)
            if d < best_d:
                best_d = d
                best_s = st["id"]
        df.at[idx, "zone"] = best_s
        df.at[idx, "dist_to_station_m"] = best_d
    return df


def feasibility_check(df, station_limit_pct, v_cruise, d_flight):
    """V19'un STATION_LIMIT_PCT enerji butcesine gore menzil disinda
    hex var mi kontrolu. Voronoi feasibility'sini garanti eder."""
    max_flight_min = station_limit_pct / d_flight        # %2.5 / %2 = 1.25 dk
    max_range_m = max_flight_min * 60 * v_cruise         # 1.25 * 60 * 15 = 1125 m
    out_of_range = df[df["dist_to_station_m"] > max_range_m]
    return max_range_m, out_of_range


def export_zone_csvs(df_partitioned, output_dir, original_columns):
    """Her zone icin ayri CSV. V19 load_data() fonksiyonu icin
    orijinal kolon yapisi korunur (sadece 'zone' ve 'dist_to_station_m'
    kolonlari eklenir, V19 onlari ignore edecek."""
    os.makedirs(output_dir, exist_ok=True)
    summaries = []
    for zone_id in ["S1", "S2", "S3"]:
        zone_df = df_partitioned[df_partitioned["zone"] == zone_id].copy()
        # V19 load_data sira ile id'ye gore sort eder; korunur
        zone_df = zone_df.sort_values("id").reset_index(drop=True)
        out_path = os.path.join(output_dir, f"340hex_{zone_id}_zone.csv")
        # Sadece V19'un kullandigi kolonlar + zone meta kolonlari
        keep_cols = list(original_columns) + ["zone", "dist_to_station_m"]
        zone_df[keep_cols].to_csv(out_path, index=False)
        summaries.append({
            "zone": zone_id,
            "n_hex": len(zone_df),
            "avg_risk": zone_df["TOPLAM_RISK"].mean(),
            "max_dist_m": zone_df["dist_to_station_m"].max(),
            "path": out_path,
        })
    return summaries


def plot_voronoi_partition(df_partitioned, stations, output_path):
    """Voronoi partition haritasi. Hex'ler bolgeye gore renkli,
    istasyonlar yildiz, risk gri-skali olarak overlay."""
    fig, ax = plt.subplots(figsize=(12, 10))

    # Hex'leri zone'a gore renklendir
    zone_color = {st["id"]: st["color"] for st in stations}
    for zone_id, color in zone_color.items():
        zone_df = df_partitioned[df_partitioned["zone"] == zone_id]
        # Hex boyutu risk ile orantili (yuksek risk = buyuk nokta)
        sizes = 20 + (zone_df["TOPLAM_RISK"] - 1) * 15
        ax.scatter(zone_df["Longitude"], zone_df["Latitude"],
                   c=color, s=sizes, alpha=0.65,
                   edgecolors="white", linewidth=0.4,
                   label=f"{zone_id} bolgesi ({len(zone_df)} hex)")

    # Istasyonlar (yildiz marker)
    for st in stations:
        ax.scatter(st["lon"], st["lat"],
                   marker="*", s=600, c=st["color"],
                   edgecolors="black", linewidth=1.8, zorder=10)
        ax.annotate(st["id"], xy=(st["lon"], st["lat"]),
                    xytext=(8, 8), textcoords="offset points",
                    fontsize=14, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.3",
                              fc="white", ec="black", lw=1))

    ax.set_xlabel("Boylam (Longitude)", fontsize=12)
    ax.set_ylabel("Enlem (Latitude)", fontsize=12)
    ax.set_title("340 Hex Voronoi Partition - Seferihisar Pilot Alani\n"
                 "Hex boyutu = TOPLAM_RISK, renk = atanan istasyon",
                 fontsize=13, pad=12)
    ax.legend(loc="lower right", fontsize=10, framealpha=0.95)
    ax.grid(True, alpha=0.25, linestyle="--")
    ax.set_aspect("equal", adjustable="box")

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    return output_path


# ==============================================================================
# ANA AKIS
# ==============================================================================
def main():
    print("=" * 78)
    print(" 340 HEX VORONOI PARTITION - Day 1 Matheuristic Asama 1")
    print("=" * 78)

    # 1) CSV oku
    df = pd.read_csv(INPUT_CSV)
    df.columns = df.columns.str.strip().str.replace("\ufeff", "")
    print(f"\n[1/4] Veri okundu: {len(df)} hex, {len(df.columns)} kolon")
    original_columns = list(df.columns)

    # 2) Lokal duzlemsel projeksiyon icin referans
    lat_ref = df["Latitude"].mean()
    m_per_lon = 111_000 * math.cos(math.radians(lat_ref))
    print(f"      Referans enlem: {lat_ref:.4f}  (m_per_lon = {m_per_lon:.0f})")

    # 3) Voronoi atama
    df_part = assign_voronoi(df, STATIONS, m_per_lon)
    print(f"\n[2/4] Voronoi atama tamamlandi.")
    for st in STATIONS:
        zone_df = df_part[df_part["zone"] == st["id"]]
        print(f"      {st['id']}: {len(zone_df):3d} hex  "
              f"avg_risk={zone_df['TOPLAM_RISK'].mean():.2f}  "
              f"max_dist={zone_df['dist_to_station_m'].max():.0f}m")

    # 4) Feasibility kontrolu
    max_range, oor = feasibility_check(df_part, STATION_LIMIT_PCT_340,
                                        V_CRUISE, D_FLIGHT)
    print(f"\n[3/4] Menzil kontrolu (STATION_LIMIT_PCT={STATION_LIMIT_PCT_340}%):")
    print(f"      Maksimum istasyon-hex menzili: {max_range:.0f} m")
    if len(oor) == 0:
        print(f"      ✓ Tum hex'ler menzilde, Voronoi enerji-feasible.")
    else:
        print(f"      ✗ DIKKAT: {len(oor)} hex menzil disinda!")
        print(oor[["id", "zone", "dist_to_station_m"]].head(10))

    # 5) Zone CSV'lerini yaz
    summaries = export_zone_csvs(df_part, OUTPUT_DIR, original_columns)
    print(f"\n[4/4] Zone CSV'leri yazildi -> {OUTPUT_DIR}")
    for s in summaries:
        print(f"      {s['zone']}_zone.csv: {s['n_hex']} hex, "
              f"avg_risk={s['avg_risk']:.2f}, max_dist={s['max_dist_m']:.0f}m")

    # 6) Harita
    png_path = os.path.join(OUTPUT_DIR, "voronoi_partition.png")
    plot_voronoi_partition(df_part, STATIONS, png_path)
    print(f"\n      Harita yazildi: {png_path}")

    print("\n" + "=" * 78)
    print(" PARTITION TAMAMLANDI. Bir sonraki adim: v25_zone_runner.py koşturma.")
    print("=" * 78)


if __name__ == "__main__":
    main()
