# -*- coding: utf-8 -*-
"""Demo ile proje kodu arasindaki kopru.

model/ klasorundeki kodlar proje deposundan DEGISTIRILMEDEN alinmistir.
Burada yalnizca o kod cagrilir ve cikti haritada oynatilacak bicime cevrilir.
Gurobi gerekmez: basit kural (greedy_start) ve ALNS (alns_v29) kullanilir.
"""
import contextlib
import io
import math
import os
import sys
import tempfile

os.environ.setdefault("MPLBACKEND", "Agg")
KOK = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(KOK, "model"))

import pandas as pd            # noqa: E402
import alns_v29 as A           # noqa: E402
import ktsdp_v27 as K          # noqa: E402
import proje_ayarlari as PA    # noqa: E402
from olcek_kosum import dron_dagilimi  # noqa: E402

VARSAYILAN_DRON = {"44": 7, "110": 15, "340": 51}
DRON_ARALIK = {"44": (3, 12), "110": (6, 24), "340": (30, 66)}


def risk_tablosu(olcek):
    return pd.read_csv(PA.RISK_CSV[olcek]).sort_values("id").reset_index(drop=True)


def bolge_tablosu():
    """340 hucreyi en yakin istasyona ayirir (partition_zones.py ile ayni kural)."""
    df = risk_tablosu("340")
    mlon = 111_000 * math.cos(math.radians(df.Latitude.mean()))
    df["zone"] = [min(PA.STATIONS, key=lambda s: ((s["lon"] - lo) * mlon) ** 2
                      + ((s["lat"] - la) * 111_000) ** 2)["id"]
                  for la, lo in zip(df.Latitude, df.Longitude)]
    return df


def bolge_dronlari(n):
    """n dronu V29'daki 16-20-15 oranina gore bolgelere dagitir."""
    oran = PA.ZONE_DRONES_V29
    top = sum(oran.values())
    pay = {z: n * v / top for z, v in oran.items()}
    say = {z: int(p) for z, p in pay.items()}
    for z in sorted(pay, key=lambda z: say[z] - pay[z])[: n - sum(say.values())]:
        say[z] += 1
    return say


class _Dekoder(A.Dekoder):
    """ALNS calisirken ilerlemeyi bildirebilen dekoder."""
    kanca = None

    def coz(self, *a, **k):
        if self.kanca:
            self.kanca()
        return super().coz(*a, **k)


def _cfg(olcek, n):
    c = K.Config()
    c.KOL = "A"
    c.UC_MALIYET, c.UC_AGIRLIK = True, 6.0
    ayar = K._SCALE_SOLVER["110" if olcek == "340" else olcek]
    c.K_HEX_NEIGHBORS = ayar["K_HEX_NEIGHBORS"]
    c.STATION_LIMIT_PCT = ayar["STATION_LIMIT_PCT"]
    c.HEX_CSV = PA.RISK_CSV[olcek]
    c.DRONES_HOME = dron_dagilimi(n)
    return c


def dekoderler(olcek, n):
    if olcek != "340":
        return [_Dekoder(K, _cfg(olcek, n))]
    df = bolge_tablosu()
    aralik = (float(df.TOPLAM_RISK.min()), float(df.TOPLAM_RISK.max()))
    cikti = []
    with tempfile.TemporaryDirectory() as tmp:
        for z, m in bolge_dronlari(n).items():
            yol = os.path.join(tmp, z + ".csv")
            df[df.zone == z].to_csv(yol, index=False)
            c = _cfg("340", m)
            c.HEX_CSV = yol
            st = PA.station(z)
            c.STATIONS = [{"id": z, "lat": st["lat"], "lon": st["lon"]}]
            c.DRONES_HOME = {f"D{i + 1}": z for i in range(m)}
            c.RISK_ARALIGI = aralik
            cikti.append(_Dekoder(K, c))
    return cikti


def _gun(D, w):
    """Tum gunun ayrintili plani: konum, batarya, eylem, hucre bekleme suresi."""
    c, T = D.cfg, D.cfg.BLOCK_LEN
    loc = {d: D.home[d] for d in D.DRONES}
    E = {d: c.E_CAP for d in D.DRONES}
    tau = {i: 0.0 for i in D.hex_ids}
    dr = {d: {"home": D.home[d], "pos": [loc[d]], "E": [100.0], "act": []} for d in D.DRONES}
    hx = {i: {"tau": [0], "gec": 0.0, "maks": 0.0, "ziyaret": 0} for i in D.hex_ids}
    for b in range(D.N):
        g = K.greedy_start(c, D.V, D.hex_ids, D.stn_ids, D.DRONES, D.home, D.travel_energy,
                           D.allowed, loc, E, tau, D.risks, D.mi[b], b == D.N - 1,
                           D.NOFLY[b], D.SCALE[b], prio=(w or {}).get(b))
        at = {(d, t): v for d, v, t in g["at"]}
        hareket = {(d, t) for d, _, _, t in g["x"]}
        ziyaret = {(d, t) for d, _, t in g["visit"]}
        sarj = {(d, t) for d, _, t in g["charging"]}
        for d in D.DRONES:
            for t in range(T):
                dr[d]["act"].append("m" if (d, t) in hareket else "v" if (d, t) in ziyaret
                                    else "c" if (d, t) in sarj else "i")
                dr[d]["pos"].append(at[(d, t + 1)])
                dr[d]["E"].append(round(g["E"][(d, t + 1)], 1))
        for i in D.hex_ids:
            for t in range(T):
                s = g["slack"][(i, t)]
                hx[i]["gec"] += s
                hx[i]["maks"] = max(hx[i]["maks"], s)
                hx[i]["tau"].append(int(round(g["tau"][(i, t + 1)])))
        for _, i, _ in g["visit"]:
            hx[i]["ziyaret"] += 1
        E = {d: g["E"][(d, T)] for d in D.DRONES}
        tau = {i: min(g["tau"][(i, T)], 1400.0) for i in D.hex_ids}
    for i in D.hex_ids:
        hx[i]["mi"] = D.mi[0][i]
        hx[i]["risk"] = D.risks[i]
    return dr, hx


def plan(olcek, n, sure_s=0, ilerleme=None):
    """sure_s=0: basit kural; >0: toplam sure_s saniye ALNS."""
    import time
    Ds = dekoderler(olcek, n)
    dronlar, hucreler, gunluk = {}, {}, []
    t0 = time.time()
    for k, D in enumerate(Ds):
        w = {}
        if sure_s:
            if ilerleme:
                D.kanca = lambda: ilerleme(min(1.0, (time.time() - t0) / sure_s))
            with contextlib.redirect_stdout(io.StringIO()):
                w = A.alns(D, sure_s / len(Ds))[0]
            D.kanca = None
        dr, hx = _gun(D, w)
        for d in dr.values():
            dronlar[f"D{len(dronlar) + 1}"] = d
        hucreler.update(hx)
    ihtiyac = sum(1440 / h["mi"] for h in hucreler.values())
    ozet = {
        "gecikme": sum(h["gec"] for h in hucreler.values()),
        "geciken": sum(h["gec"] > 0 for h in hucreler.values()),
        "maks": max(h["maks"] for h in hucreler.values()),
        "ziyaret": sum(h["ziyaret"] for h in hucreler.values()),
        "doluluk": 100 * ihtiyac / (12 * 5 * n),
        "sure": time.time() - t0,
    }
    return {"dron": dronlar, "hucre": hucreler, "ozet": ozet}
