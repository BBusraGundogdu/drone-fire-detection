# -*- coding: utf-8 -*-
"""
================================================================================
ALNS_MAIN_110HEX.PY  --  110 Hex MILP Baseline ile Karsilastirma
================================================================================
Amac:
  110 hex N_d=9 MILP baseline'ini ALNS ile yeniden coz, sonuclari MILP 
  optimumuna karsi olc.
  
  Akademik amac: 
    "ALNS, MILP optimumunun ulasilabildigi olcekte ne kadar yaklasir?"
    Bu, ALNS'in kalite garantisini gosteren kritik bir kanit.

Konfigurasyon:
  - 9 dron (MILP baseline ile aynı)
  - 110 hex (340'in altsetidir, S1+S2+S3 zone'lar Voronoi ile)
  - 3 istasyon (S1, S2, S3)
  - ALNS-tuned obj (kapsama-odakli)
  - 1000 iterasyon

Beklenen:
  MILP baseline: slack 635,904 dk, kapsama %100, ihlal 80
  ALNS sonucu  : ?
================================================================================
"""

import os
import sys
import time
import random
import pandas as pd

# Lokal modul'leri import et
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from solution import Solution, Config, STATIONS, compute_max_interval
import proje_ayarlari as PA   # solution.py proje kokunu sys.path'e ekler
from destroy_ops import get_destroy_op, DESTROY_OPERATORS
from repair_ops import get_repair_op, REPAIR_OPERATORS
from acceptance import SimulatedAnnealing
from adaptive_weights import AdaptiveWeights
from collections import defaultdict
import math


# ==============================================================================
# YAPILANDIRMA
# ==============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# [V27] Etiket (kol/gun) komut satirindan:  python alns_main_110hex.py kolA
ETIKET = sys.argv[1] if len(sys.argv) > 1 else PA.VARSAYILAN_ETIKET

# 110 hex aggregate klasoru (convert_110hex_to_aggregate.py uretti)
AGGREGATE_DIR = PA.agg110_dir(ETIKET)
HEX_CSV = PA.RISK_CSV["110"]
# MILP referansi (ktsdp_v27, HEX_SCALE="110") -- kiyaslama buradan okunur
MILP_DIR = PA.ktsdp_result_dir("110", ETIKET)

# Dron dagilimi ktsdp_v27 ile AYNI (proje_ayarlari.DRONES_HOME["110"])
_HOMES_110 = PA.DRONES_HOME["110"]
ZONE_DRONE_COUNTS_110 = {z: sum(1 for h in _HOMES_110.values() if h == z)
                         for z in PA.STATION_IDS}
# MILP dron adi (D1..D9, global) -> (bolge, bolge-ici sira)
DRONE_REMAP = {}
for _z in PA.STATION_IDS:
    for _k, _d in enumerate([d for d, h in _HOMES_110.items() if h == _z], 1):
        DRONE_REMAP[_d] = (_z, f"D{_k}")

OUTPUT_DIR = PA.alns_output_dir("110", ETIKET)


# ==============================================================================
# 110 HEX WARM-START
# ==============================================================================
def load_110hex_warmstart(aggregate_dir=None, hex_csv=None, verbose=True):
    """110 hex MILP baseline'dan ALNS warm-start cozumu kur."""
    if aggregate_dir is None:
        aggregate_dir = AGGREGATE_DIR
    if hex_csv is None:
        hex_csv = HEX_CSV
    
    cfg = Config()
    
    if verbose:
        print("="*78)
        print(" 110 HEX MILP BASELINE -> ALNS WARMSTART")
        print("="*78)
    
    # 1) Hex info yukle
    df_main = pd.read_csv(hex_csv)
    df_main.columns = df_main.columns.str.strip().str.replace("\ufeff", "")
    
    # 110 hex ID listesi
    hex_z = pd.read_csv(os.path.join(aggregate_dir, "aggregate_hex_ziyaret.csv"))
    hex_ids_110 = set(hex_z["hex"].str.replace("H", "").astype(int))
    
    df_110 = df_main[df_main["id"].isin(hex_ids_110)].copy()
    
    risk_min = df_110["TOPLAM_RISK"].min()
    risk_max = df_110["TOPLAM_RISK"].max()
    
    # Hex -> zone (Voronoi'den)
    hex_to_zone = dict(zip(hex_z["hex"], hex_z["zone"]))
    
    lat_ref = df_110["Latitude"].mean()
    lon_ref = df_110["Longitude"].mean()
    m_per_lon = 111_000 * math.cos(math.radians(lat_ref))
    
    hex_info = {}
    coords = {}
    for _, row in df_110.iterrows():
        hid = f"H{int(row['id'])}"
        if hid not in hex_to_zone:
            continue
        risk = float(row["TOPLAM_RISK"])
        hex_info[hid] = {
            "zone": hex_to_zone[hid],
            "risk": risk,
            "max_interval": compute_max_interval(risk, risk_min, risk_max, cfg),
            "lat": row["Latitude"],
            "lon": row["Longitude"],
        }
        coords[hid] = (
            (row["Longitude"] - lon_ref) * m_per_lon,
            (row["Latitude"]  - lat_ref) * 111_000,
        )
    
    # Istasyon koordinatlari
    for sid, st in STATIONS.items():
        coords[sid] = (
            (st["lon"] - lon_ref) * m_per_lon,
            (st["lat"] - lat_ref) * 111_000,
        )
    
    if verbose:
        print(f"\n[1/4] Hex bilgisi yuklendi: {len(hex_info)} hex")
        for z in ["S1", "S2", "S3"]:
            zc = sum(1 for h, i in hex_info.items() if i["zone"] == z)
            print(f"      {z}: {zc} hex")
    
    # 2) 9 dron tanimla (3-3-3)
    drones = {}
    for zone, n_drones in ZONE_DRONE_COUNTS_110.items():
        for i in range(1, n_drones + 1):
            dkey = (zone, f"D{i}")
            drones[dkey] = {
                "home": zone,
                "schedule": [zone] * (cfg.T_TOTAL + 1),
                "energy":   [cfg.E_CAP] * (cfg.T_TOTAL + 1),
                "actions":  ["idle"] * cfg.T_TOTAL,
            }
    
    if verbose:
        print(f"\n[2/4] Dron yapilari kuruldu: {len(drones)} dron "
              f"({'-'.join(str(n) for n in ZONE_DRONE_COUNTS_110.values())})")
    
    # 3) Aggregate CSV'leri oku ve schedule'a yansit
    har = pd.read_csv(os.path.join(aggregate_dir, "aggregate_hareketler.csv"))
    den = pd.read_csv(os.path.join(aggregate_dir, "aggregate_denetimler.csv"))
    
    # MILP baseline'da dron isimleri D1-D9 (globall)
    # Burada (zone, D1-D3) gibi tuple key uretmek lazim
    # 110 hex MILP'te D1 S1'in 1.dronuydu, D4 S2'nin 1.dronu, vs.
    # Dronut atamasi: 
    #   D1, D2, D3 -> S1 (sirayla D1, D2, D3)
    #   D4, D5, D6 -> S2 (sirayla D1, D2, D3)
    #   D7, D8, D9 -> S3 (sirayla D1, D2, D3)
    
    # [V27] DRONE_REMAP modul basinda proje_ayarlari'ndan uretiliyor.
    
    # Hareketleri schedule'a yansit
    for _, row in har.iterrows():
        dkey = DRONE_REMAP.get(row['dron'])
        if dkey not in drones:
            continue
        blok = int(row['blok'])
        t_blok = int(row['t_dilim_blok_ici'])
        t_global = (blok - 1) * cfg.BLOCK_LEN + t_blok
        kaynak = row['kaynak']
        hedef = row['hedef']
        
        if t_global < cfg.T_TOTAL:
            drones[dkey]["actions"][t_global] = "move"
            drones[dkey]["schedule"][t_global] = kaynak
            if t_global + 1 <= cfg.T_TOTAL:
                drones[dkey]["schedule"][t_global + 1] = hedef
    
    # Denetimleri schedule'a yansit
    hex_visits = defaultdict(list)
    for _, row in den.iterrows():
        dkey = DRONE_REMAP.get(row['dron'])
        if dkey not in drones:
            continue
        blok = int(row['blok'])
        t_blok = int(row['t_dilim_blok_ici'])
        t_global = (blok - 1) * cfg.BLOCK_LEN + t_blok
        hex_id = row['hex']
        
        if t_global < cfg.T_TOTAL:
            if drones[dkey]["actions"][t_global] == "idle":
                drones[dkey]["actions"][t_global] = "visit"
            drones[dkey]["schedule"][t_global] = hex_id
        
        hex_visits[hex_id].append(t_global)
    
    if verbose:
        n_visits = sum(len(v) for v in hex_visits.values())
        print(f"\n[3/4] Schedule'lar dolduruldu:")
        print(f"      Toplam ziyaret: {n_visits}")
        print(f"      Ziyaret edilen hex: {len(hex_visits)}")
    
    # 4) Enerji hesapla
    hover_per_visit = cfg.D_HOVER * cfg.HOVER_TIME_MIN
    for dkey, info in drones.items():
        E = cfg.E_CAP
        info["energy"][0] = E
        for t in range(cfg.T_TOTAL):
            action = info["actions"][t]
            delta = 0.0
            if action == "move":
                src = info["schedule"][t]
                dst = info["schedule"][t + 1] if t + 1 < len(info["schedule"]) else src
                if src in coords and dst in coords and src != dst:
                    xa, ya = coords[src]
                    xb, yb = coords[dst]
                    d_m = math.hypot(xa - xb, ya - yb)
                    t_min = d_m / cfg.V_CRUISE / 60.0
                    delta = -cfg.D_FLIGHT * t_min
            elif action == "visit":
                delta = -hover_per_visit
            elif action == "charge":
                delta = cfg.C_RATE * cfg.DELTA_T
            
            E = max(cfg.E_MIN, min(cfg.E_CAP, E + delta))
            info["energy"][t + 1] = E
    
    # Charge action ekle (home'da idle ve enerji < E_CAP)
    for dkey, info in drones.items():
        home = info["home"]
        for t in range(cfg.T_TOTAL):
            if info["actions"][t] == "idle" and info["schedule"][t] == home:
                if info["energy"][t] < cfg.E_CAP - 0.5:
                    info["actions"][t] = "charge"
    
    if verbose:
        print(f"\n[4/4] Enerji + charging hesaplandi.")
    
    # Solution objesini kur
    sol = Solution(cfg)
    sol.drones = drones
    sol.hex_visits = hex_visits
    sol.hex_info = hex_info
    sol.coords = coords
    
    if verbose:
        print(f"\n" + "="*78)
        print(" WARMSTART OZETI")
        print("="*78)
        print(f"  {sol.summary()}")
        kpis = sol.get_kpis()
        for z, zc in kpis["zone_coverage"].items():
            print(f"  {z}: {zc['visited']}/{zc['total']} ({zc['pct']:.1f}%)")
    
    return sol


# ==============================================================================
# ALNS KONFIGURASYONU (110 hex icin)
# ==============================================================================
class ALNSConfig110:
    MAX_ITERATIONS = 1000
    TIME_LIMIT_SECONDS = 3600   # 1 saat (110 hex daha kucuk problem)
    DESTROY_RATE = 0.15
    REHEATING_THRESHOLD = 300
    SEGMENT_LENGTH = 100
    
    SA_T0_FACTOR = 0.01
    SA_COOLING_RATE = 0.998
    SA_MIN_T = 1.0
    
    AW_SIGMA_1 = 33
    AW_SIGMA_2 = 13
    AW_SIGMA_3 = 9
    AW_REACTION = 0.5
    
    DESTROY_OPS = ["random", "worst", "spatial", "time_window"]
    REPAIR_OPS = ["greedy", "regret", "risk_priority", "random"]
    
    SEED = 42
    VERBOSE = True
    REPORT_INTERVAL = 100


# ==============================================================================
# ALNS DONGUSU (alns_main.py'den kopya, 110 hex'e adapte)
# ==============================================================================
def run_alns_110(initial_solution, cfg=None, verbose=True):
    if cfg is None:
        cfg = ALNSConfig110()
    
    rng = random.Random(cfg.SEED)
    current = initial_solution
    best = current.copy()
    
    current_obj = current.evaluate()
    best_obj = current_obj
    initial_obj = current_obj
    
    sa = SimulatedAnnealing(
        T0=initial_obj * cfg.SA_T0_FACTOR,
        cooling_rate=cfg.SA_COOLING_RATE,
        min_T=cfg.SA_MIN_T,
        reheating_threshold=cfg.REHEATING_THRESHOLD,
        rng=rng,
    )
    
    aw_destroy = AdaptiveWeights(cfg.DESTROY_OPS, 
                                 sigma_1=cfg.AW_SIGMA_1, sigma_2=cfg.AW_SIGMA_2, 
                                 sigma_3=cfg.AW_SIGMA_3, reaction_factor=cfg.AW_REACTION)
    aw_repair = AdaptiveWeights(cfg.REPAIR_OPS,
                                sigma_1=cfg.AW_SIGMA_1, sigma_2=cfg.AW_SIGMA_2, 
                                sigma_3=cfg.AW_SIGMA_3, reaction_factor=cfg.AW_REACTION)
    
    history = {"iteration": [], "current_obj": [], "best_obj": [], "temperature": [],
               "destroy_op": [], "repair_op": [], "outcome": [], "coverage_pct": []}
    
    if verbose:
        print("\n" + "="*78)
        print(" ALNS 110 HEX KOSUM BAŞLIYOR")
        print("="*78)
        print(f"  Baslangic obj : {initial_obj:.0f}")
        print(f"  Max iter      : {cfg.MAX_ITERATIONS}")
        print(f"  Time limit    : {cfg.TIME_LIMIT_SECONDS}s")
        print()
        print(f"{'Iter':>6} {'Current':>14} {'Best':>14} {'T':>10} {'D-op':>14} {'R-op':>14} {'Outcome':>16} {'Cov%':>7}")
        print("-"*120)
    
    t_start = time.time()
    
    for it in range(cfg.MAX_ITERATIONS):
        if time.time() - t_start > cfg.TIME_LIMIT_SECONDS:
            break
        
        d_name = aw_destroy.select(rng)
        r_name = aw_repair.select(rng)
        
        candidate = current.copy()
        destroy_op = get_destroy_op(d_name)
        destroyed = destroy_op(candidate, destroy_rate=cfg.DESTROY_RATE, rng=rng)
        
        repair_op = get_repair_op(r_name)
        repair_op(candidate, destroyed_list=destroyed, rng=rng)
        
        candidate_obj = candidate.evaluate()
        outcome = "rejected"
        accepted = sa.accept(candidate_obj, current_obj)
        
        if accepted:
            if candidate_obj < best_obj:
                best = candidate.copy()
                best_obj = candidate_obj
                outcome = "new_best"
            elif candidate_obj < current_obj:
                outcome = "improvement"
            else:
                outcome = "accepted_worse"
            current = candidate
            current_obj = candidate_obj
        
        aw_destroy.update(d_name, outcome)
        aw_repair.update(r_name, outcome)
        
        if (it + 1) % cfg.SEGMENT_LENGTH == 0:
            aw_destroy.normalize_weights()
            aw_repair.normalize_weights()
        
        sa.cool()
        
        cov = candidate.get_kpis()["coverage_pct"]
        history["iteration"].append(it)
        history["current_obj"].append(current_obj)
        history["best_obj"].append(best_obj)
        history["temperature"].append(sa.T)
        history["destroy_op"].append(d_name)
        history["repair_op"].append(r_name)
        history["outcome"].append(outcome)
        history["coverage_pct"].append(cov)
        
        if verbose and (it % cfg.REPORT_INTERVAL == 0 or outcome == "new_best"):
            print(f"{it:>6} {current_obj:>14.0f} {best_obj:>14.0f} {sa.T:>10.1f} "
                  f"{d_name:>14} {r_name:>14} {outcome:>16} {cov:>6.1f}%")
    
    total_time = time.time() - t_start
    
    if verbose:
        print()
        print("="*78)
        print(" ALNS 110 HEX KOSUM SONLANDI")
        print("="*78)
        print(f"  Toplam iter   : {len(history['iteration'])}")
        print(f"  Toplam sure   : {total_time:.1f}s ({total_time/60:.1f}dk)")
        print(f"  Baslangic obj : {initial_obj:.0f}")
        print(f"  Final obj     : {best_obj:.0f}")
        print(f"  Iyilesme      : {100*(initial_obj-best_obj)/initial_obj:.1f}%")
        print()
        kpis = best.get_kpis()
        print(f"  Final cozum:")
        print(f"    Kapsama : {kpis['coverage_pct']:.1f}%")
        print(f"    Ihlal   : {kpis['violations']}")
        print(f"    Slack   : {kpis['slack_total']:.0f}")
        for z, zc in kpis["zone_coverage"].items():
            print(f"    {z}: {zc['visited']}/{zc['total']} ({zc['pct']:.1f}%)")
    
    return best, history


# ==============================================================================
# ANA
# ==============================================================================
def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Warm-start
    sol = load_110hex_warmstart(verbose=True)
    
    # ALNS koş
    _t0 = time.time()
    best, history = run_alns_110(sol, verbose=True)
    alns_runtime_min = (time.time() - _t0) / 60.0
    
    # Cikti CSV'leri (kisa ozet)
    pd.DataFrame(history).to_csv(
        os.path.join(OUTPUT_DIR, "alns_110hex_history.csv"), index=False)
    
    kpis = best.get_kpis()
    with open(os.path.join(OUTPUT_DIR, "alns_110hex_summary.txt"), 
              "w", encoding="utf-8") as f:
        f.write("ALNS 110 HEX KOSUM SONUC RAPORU\n")
        f.write("=" * 78 + "\n\n")
        f.write(f"Toplam iter   : {len(history['iteration'])}\n")
        f.write(f"Kapsama       : {kpis['coverage_pct']:.1f}%\n")
        f.write(f"Ihlal         : {kpis['violations']}\n")
        f.write(f"Slack toplam  : {kpis['slack_total']:.0f}\n")
        f.write(f"Objektif      : {kpis['objective']:.0f}\n")
        f.write(f"\nZone bazli:\n")
        for z, zc in kpis["zone_coverage"].items():
            f.write(f"  {z}: {zc['visited']}/{zc['total']} ({zc['pct']:.1f}%)\n")
    
    # ============== MILP vs ALNS KIYASLAMA ==============
    print()
    print("="*78)
    print(" MILP BASELINE vs ALNS - 110 HEX KIYASLAMA")
    print("="*78)
    print()
    print(f"{'Metrik':<25}{'MILP (ktsdp_v27)':<25}{'ALNS (110 hex)':<25}{'Fark':<15}")
    print("-"*78)
    
    # [V27] MILP degerleri ktsdp_v27 110 ciktisindan okunur (eskiden
    # duzeltme oncesi veriyle elde edilmis tez degerleri elle yaziliydi).
    blok_m = pd.read_csv(os.path.join(MILP_DIR, "blok_ozet.csv"))
    hex_m = pd.read_csv(os.path.join(MILP_DIR, "hex_ziyaret_ozet.csv"))
    milp_slack = float(blok_m["toplam_slack_dk"].sum())
    milp_violations = int((hex_m["ihlal"] == "VAR").sum())
    milp_coverage = 100.0 * float((hex_m["ziyaret_sayisi"] > 0).mean())
    milp_runtime = float(blok_m["runtime_s"].sum()) / 60.0
    
    alns_slack = kpis['slack_total']
    alns_violations = kpis['violations']
    alns_coverage = kpis['coverage_pct']
    alns_runtime = alns_runtime_min   # [V27] eskiden hep 0 hesaplaniyordu
    
    slack_diff = ((alns_slack - milp_slack) / milp_slack * 100
                  if milp_slack > 0 else float("nan"))
    
    print(f"{'Kapsama':<25}{milp_coverage:.1f}%{'':<20}{alns_coverage:.1f}%{'':<20}{(alns_coverage-milp_coverage):.1f} puan")
    print(f"{'Slack (dk)':<25}{milp_slack:,.0f}{'':<13}{alns_slack:,.0f}{'':<10}{slack_diff:+.1f}%")
    print(f"{'Ihlal':<25}{milp_violations}{'':<22}{alns_violations}{'':<22}{alns_violations-milp_violations:+d}")
    print(f"{'Runtime (dk)':<25}{milp_runtime:.1f}{'':<19}{alns_runtime:.1f}{'':<19}")
    
    print()
    print("AKADEMIK YORUM:")
    if milp_slack <= 0:
        print(f"  MILP referansinda slack 0; ALNS slack = {alns_slack:,.0f} dk")
        print(f"  -> Oran tanimsiz; kapsama ve ihlal ile karsilastirin")
    elif alns_slack <= milp_slack * 1.1:
        print(f"  ALNS, MILP optimumuna COK YAKIN (%{abs(slack_diff):.1f} sapma)")
        print(f"  -> Hibrit yontemin kalite garantisi guclu")
    elif alns_slack <= milp_slack * 2:
        print(f"  ALNS, MILP'in {alns_slack/milp_slack:.2f}x'i kadar slack uretiyor")
        print(f"  -> Kabul edilebilir kalite kaybi")
    else:
        print(f"  ALNS, MILP'ten {alns_slack/milp_slack:.2f}x daha kotu")
        print(f"  -> Buyuk olceklerin yegane secenegidir")
    
    print(f"\n[CIKTILAR] {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
