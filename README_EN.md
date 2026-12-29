# Multi-Drone Routing under Dynamic Environmental Constraints: Preventive Wildfire Detection

> This work is supported by the **TÜBİTAK 2209-A Research Projects Support Programme for Undergraduate Students** (project no: 1919B012523616).

This repository contains the code and data for a multi-drone patrol routing and charging-scheduling model for early wildfire detection in the Seferihisar–Teos wildland–urban interface (İzmir, Türkiye). Hexagonal cells are visited at risk-based intervals that change with the hourly Fire Weather Index (FWI). Wind above a threshold forbids flight and increases energy use.

Code comments and detailed documentation are in Turkish.

## Project

| | |
|---|---|
| Project lead | Büşra GÜNDOĞDU |
| Student researcher | Firdevs KUTLU |
| Advisor | Prof. Dr. Şener AKPINAR (Dokuz Eylül University, Industrial Engineering) |
| Funding | TÜBİTAK 2209-A, 1919B012523616 (17 June 2026 – 17 June 2027) |
| Pilot area | Seferihisar–Teos wildland–urban interface; 44, 110 and 340 hexagonal cells |

The work was also carried out as the team's graduation project in Industrial Engineering at Dokuz Eylül University (Gündoğdu and Kutlu, 2026). This repository is the current version and replaces the graduation project version.

![Risk map and stations](sekiller/risk_haritasi_istasyonlar.png)

## What is included?

- **Risk map data** (`risk_44_yeni.csv`, `risk_110_yeni.csv`, `risk_340_yeni.csv`): weighted risk score with five components (vegetation, building density, slope, proximity to roads, historical/protected areas).
- **Weather and fire danger module** (`hava_hazirla.py`, `fwi.py`, `weather.py`): hourly ERA5 data for June–September 2015–2025, the Canadian FWI system, local percentile thresholds, wind-based flight bans and an energy model.
- **Rolling-horizon MILP** (`ktsdp_v27.py`): 12 blocks × 2 hours with 10-minute time slots; includes the terminal cost (V28) and the first-visit reward (V29).
- **Large scale** (`partition_zones.py`, `v25_zone_runner.py`, `aggregate_zones.py`): splitting the 340 cells into station zones and merging the results.
- **Full-day ALNS** (`alns_v29.py`): adaptive large neighbourhood search over the priority coefficients of the simple rule; every solution satisfies all model constraints.
- **Experiment scripts** (`kol_bc_kosum.py`, `olcek_kosum.py`, `ruzgar_duyarlilik.py`, `rejim_duyarlilik.py`, `alns_tohum.py`, `uc_kosum.py`, `odul_test.py`).
- `alns/`: metaheuristic code from the graduation project period (kept for comparison).
- `drone-demo/`: interactive Streamlit demo (Gurobi not required).
- `sonuclar_ozet/`: summary result tables used in the report.
- `docs/CALISTIRMA.md`: detailed run guide for all steps (in Turkish).

## Installation

```bash
pip install -r requirements.txt
```

The solver is **Gurobi**, which requires a valid licence (academic licences are free). Do not add the licence file (`gurobi.lic`) to the repository.

## Quick start

```bash
python hava_hazirla.py          # weather data + FWI thresholds (once, needs internet)
python ktsdp_v27.py             # 44 cells, Arm A (no weather)
python kol_bc_kosum.py          # 44 cells, Arms B/C, four representative days
python alns_v29.py 44 hepsi     # full-day ALNS
python sekil_ciz.py             # risk map figure
```

For details and the 110/340-cell steps, see [`docs/CALISTIRMA.md`](docs/CALISTIRMA.md).

## Main results

Total delay (the sum of minutes by which the allowed revisit interval is exceeded, in min·slot; lower is better), V29 model:

| Cells | Scenario | Simple rule | Gurobi (rolling horizon) | ALNS (full day) |
|---|---|---:|---:|---:|
| 44 | Normal day | 5,501 | 4,400 | 2,256 |
| 44 | High-danger day | 24,530 | 22,242 | 16,470 |
| 110 | Normal day | 34,579 | 44,977 | 18,927 |
| 110 | High-danger day | 92,174 | 116,653 | 72,664 |
| 340 | No weather (Arm A) | 7,035 | 13,283 | 107 |
| 340 | Normal day | 127,853 | 191,727 | 70,771 |

The full-day ALNS gave the lowest delay at every scale. All results: `sonuclar_ozet/kural_gurobi_alns_tum.csv`.

Fleet size (110 cells, Arm A, simple rule), utilisation / delay in min·slot: 9 drones 102% / 88,221; 12 drones 77% / 17,097; 15 drones 61% / 1,763. File: `sonuclar_ozet/filo_110_kolA_kural.csv`.

Sensitivity and repeat analyses (44 cells):
- No-fly wind threshold 9.25 / 10 / 12 m/s, simple rule: `sonuclar_ozet/ruzgar_ozeti_kural.csv` (`python ruzgar_duyarlilik.py --kural`)
- Danger regime multipliers, loose / current / strict set, simple rule: `sonuclar_ozet/rejim_ozeti_kural.csv` (`python rejim_duyarlilik.py`)
- ALNS repeated with different random seeds (42, 1, 7): `sonuclar_ozet/alns_tohum_ozeti.csv` (`python alns_tohum.py`). ALNS gave lower delay than Gurobi for every seed.

## Known limitations

- The energy model covers flight energy and a 1-minute scan within a time slot; hovering for the rest of the slot is not included. The assumed consumption of 2% per minute corresponds to 50 minutes of flight (DJI M30T: 41 minutes at most). Fleet size is therefore underestimated. We expect the comparison between methods to be little affected, but this has not been tested.
- The danger regime multipliers (1.6 / 1.0 / 0.7 / 0.5), the revisit interval limits (180–360 min) and the risk weights are design assumptions.
- The danger classes have not been validated against real fire records. Gurobi and the simple rule were run once per scenario; ALNS was run with three seeds on 44 cells and one seed on 110 and 340 cells.

## Data sources

- Weather: ERA5 reanalysis (Hersbach et al., 2020) via Open-Meteo (Zippenfenig, 2023). Open-Meteo data is licensed under CC BY 4.0.
- Risk map: CORINE Land Cover, OpenStreetMap, SRTM.
- Drone and station parameters: DJI Matrice 30T and DJI Dock technical specifications.

## Citation

> Gündoğdu, B. and Kutlu, F. (2026). *Dinamik Çevresel Kısıtlar Altında Çoklu-Drone İşbirlikçi Rotalama Modeli Geliştirilmesi: Önleyici Orman Yangını Tespiti Uygulaması* (TÜBİTAK 2209-A, 1919B012523616). https://github.com/BBusraGundogdu/drone-fire-detection

## Use of generative AI

In line with the TÜBİTAK guide on generative AI, we state that Anthropic's Claude was used for writing code, debugging and analysing results. Modelling decisions were made by the project team and the advisor, and all runs were carried out by the team.
