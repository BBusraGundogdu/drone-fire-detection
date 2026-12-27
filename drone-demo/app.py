# -*- coding: utf-8 -*-
import json
import math
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import planlayici as P
from metin import EN, TR

KOK = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="Drone Patrol Planner", page_icon="🔥", layout="wide")
st.markdown("<style>.block-container{padding-top:2.6rem;max-width:1180px}h1{font-size:2.1rem!important}</style>", unsafe_allow_html=True)

ust, sag = st.columns([5, 1.3])
dil = sag.radio(TR["dil"], ["Türkçe", "English"], horizontal=True, label_visibility="collapsed")
L = TR if dil == "Türkçe" else EN
tr = L is TR
ust.title(L["baslik"])
st.write(L["alt"])


def fmt(x, n=0):
    s = f"{x:,.{n}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".") if tr else s


def yuzde(x):
    return f"%{fmt(x)}" if tr else f"{fmt(x)}%"


@st.cache_data
def sablon():
    oku = lambda *p: open(os.path.join(KOK, *p), encoding="utf-8").read()
    return (oku("harita.html").replace("__LEAFLET_CSS__", oku("data", "leaflet.css"))
            .replace("__LEAFLET_JS__", oku("data", "leaflet.js")))


BIL = ["toplam", "risk_bitki", "risk_bina", "risk_egim", "risk_yol", "risk_hist"]


def harita(veri, yukseklik):
    veri.update(metin=L["js"], dil="tr" if tr else "en",
                ist=[{"id": s["id"], "la": s["lat"], "lo": s["lon"]} for s in P.PA.STATIONS])
    html = sablon().replace("__VERI__", json.dumps(veri, ensure_ascii=False))
    if hasattr(st, "iframe"):
        st.iframe(html, height=yukseklik)
    else:                       # eski Streamlit surumleri
        import streamlit.components.v1 as components
        components.html(html, height=yukseklik)


def hucreler(olcek):
    return [{"id": f"H{int(r.id)}", "la": r.Latitude, "lo": r.Longitude,
             "b": {"toplam": round(r.TOPLAM_RISK, 2), **{k: int(getattr(r, k)) for k in BIL[1:]}}}
            for r in P.risk_tablosu(olcek).itertuples()]


@st.cache_data
def alan_siniri(olcek):
    """Alt alanin dis kenarlari: komsusu alan disinda kalan altigen kenarlari."""
    d = P.risk_tablosu(olcek)
    m = 111_000 * math.cos(math.radians(P.risk_tablosu("340").Latitude.mean()))
    pts = [(r.Longitude * m, r.Latitude * 111_000) for r in d.itertuples()]
    out = []
    for x, y in pts:
        for a in range(0, 360, 60):
            nx, ny = x + 117.7 * math.cos(math.radians(a)), y + 117.7 * math.sin(math.radians(a))
            if min(math.hypot(nx - u, ny - v) for u, v in pts) > 30:
                out.append([[(y + 68 * math.sin(math.radians(a + e))) / 111_000,
                             (x + 68 * math.cos(math.radians(a + e))) / m] for e in (-30, 30)])
    return out


@st.cache_data(show_spinner=False, max_entries=40)
def kural_plani(olcek, n):
    return P.plan(olcek, n)


s1, s2, s3, s4 = st.tabs([L["s1"], L["s2"], L["s3"], L["s4"]])

with s1:
    a, b, c = st.columns([1.35, 1.3, 1.45], gap="large")
    olcek = a.radio(L["olcek"], ["44", "110", "340"], index=1, horizontal=True, key="olcek",
                    format_func=lambda o: f"{o} {L['hucre']}")
    lo, hi = P.DRON_ARALIK[olcek]
    n = b.slider(L["dron"], lo, hi, P.VARSAYILAN_DRON[olcek], key=f"n_{olcek}")
    yontem = c.radio(L["yontem"], ["kural", "alns"], horizontal=True, key="yontem", format_func=lambda y: L[y])
    p = kural = kural_plani(olcek, n)
    if yontem == "alns":
        if p["ozet"]["gecikme"] <= 1e-9:
            st.info(L["alns_0"])
        else:
            x, y = st.columns([1.2, 3], vertical_alignment="bottom")
            sure = x.select_slider(L["sure"], [10, 20, 30, 60], 20)
            anahtar = (olcek, n, sure)
            kayit = st.session_state.setdefault("alns", {})
            if y.button(L["hesapla"], type="primary"):
                cubuk = st.progress(0.0, L["calisiyor"])
                son = [0.0]

                def ilerle(v):
                    if v - son[0] > .02:
                        son[0] = v
                        cubuk.progress(v, L["calisiyor"])
                kayit.clear()
                kayit[anahtar] = P.plan(olcek, n, sure, ilerle)
                cubuk.empty()
            if anahtar in kayit:
                yeni = kayit[anahtar]
                st.success(L["alns_ok"].format(a=fmt(p["ozet"]["gecikme"]), b=fmt(yeni["ozet"]["gecikme"])))
                p = yeni
            else:
                st.info(L["alns_bekle"])
    o = p["ozet"]
    for kol, (ad, deger, alt) in zip(st.columns(5), [
            (L["k_gec"], fmt(o["gecikme"]), L["k_gec_y"]),
            (L["k_hex"], f"{o['geciken']} / {olcek}", L["k_hex_y"]),
            (L["k_maks"], f"{fmt(o['maks'])} {L['dk']}", L["k_maks_y"]),
            (L["k_dol"], yuzde(o["doluluk"]), L["k_dol_y"]),
            (L["k_ziy"], fmt(o["ziyaret"]), L["k_ziy_y"])]):
        kol.metric(ad, deger)
        kol.caption(alt)
    st.write(L["y_yok"] if o["gecikme"] <= 1e-9 else L["y_az"] if o["doluluk"] > 100 else L["y_alns" if p is not kural else "y_orta"])
    hx = hucreler(olcek)
    for h in hx:
        q = p["hucre"][h["id"]]
        h.update(mi=round(q["mi"], 1), tau=q["tau"], z=q["ziyaret"])
    harita({"mod": "plan", "hex": hx, "dron": [{"id": d, **v} for d, v in p["dron"].items()]}, 730)
    st.caption(L["not_plan"])

with s2:
    st.write(L["risk_ac"])
    harita({"mod": "risk", "hex": hucreler("340"), "bil": [{"k": k, "ad": v} for k, v in zip(BIL, L["bil"])],
            "sinir": [alan_siniri("110"), alan_siniri("44")]}, 620)
    st.subheader(L["enriskli"])
    d = P.risk_tablosu("340").nlargest(10, "TOPLAM_RISK")[["id", "TOPLAM_RISK"] + BIL[1:]]
    d["id"] = d["id"].map(lambda i: f"H{i}")
    d["TOPLAM_RISK"] = d["TOPLAM_RISK"].map(lambda v: fmt(v, 2))
    d.columns = [L["h_id"]] + L["bil"]
    st.dataframe(d, hide_index=True, width="stretch")

RENK = {"kural": "#f2a600", "gurobi": "#257de0", "alns": "#00b894"}


def sutun(x, y, renk, metin, eksen_x=None):
    f = go.Figure(go.Bar(x=x, y=y, marker=dict(color=renk, cornerradius=4), width=.5, text=metin,
                         textposition="outside", cliponaxis=False, hovertemplate="%{x}: %{text}<extra></extra>"))
    f.update_layout(height=340, margin=dict(l=10, r=10, t=30, b=10), showlegend=False,
                    separators=",." if tr else ".,", dragmode=False,
                    yaxis=dict(title=L["eks"], rangemode="tozero", tickformat=",.0f"),
                    xaxis=dict(title=eksen_x, type="category"))
    return f


with s3:
    st.write(L["kar_ac"])
    k = pd.read_csv(os.path.join(KOK, "data", "kural_gurobi_alns_tum.csv"))
    a, b = st.columns([1, 2.6])
    ol = a.radio(L["olcek"], [44, 110, 340], index=1, horizontal=True, format_func=lambda v: f"{v} {L['hucre']}", key="ol3")
    tarih = ["2022-08-15", "2017-09-02", "2023-07-14", "2019-07-01"]
    ad = {"-": L["g_a"], **dict(zip(tarih, L["g"]))}
    alt = k[(k.olcek == ol) & k.kol.isin(["A", "B"])]
    gunler = [g for g in ad if g in set(alt.gun)]
    gun = b.selectbox(L["gun"], gunler, index=gunler.index("2017-09-02"), format_func=ad.get, key=f"gun_{ol}")
    r = alt[alt.gun == gun].iloc[0]
    v = [float(r[m]) for m in RENK]
    if max(v) == 0:
        st.success(L["kar_0"])
    else:
        ikinci = min(v[:2])
        st.markdown("**" + (L["kar_s"].format(p=fmt(100 * (1 - v[2] / ikinci))) if ikinci > 0 else L["kar_e"]) + "**")
        st.plotly_chart(sutun([L["m_" + m] for m in RENK], v, list(RENK.values()), [fmt(z) for z in v]),
                        width="stretch", config={"displayModeBar": False})
    if gun == "2019-07-01":
        st.caption(L["kritik"])
    st.subheader(L["filo_b"])
    st.write(L["filo_ac"])
    f = pd.read_csv(os.path.join(KOK, "data", "filo_110_kolA_kural.csv"))
    st.plotly_chart(sutun(f.dron.astype(str), f.toplam_gecikme_dk_dilim, RENK["kural"],
                          [f"{fmt(g)} ({yuzde(q)} {L['dol']})" for g, q in zip(f.toplam_gecikme_dk_dilim, f.doluluk_yuzde)],
                          L["filo_x"]), width="stretch", config={"displayModeBar": False})
    with st.expander(L["tum"]):
        t = k[["olcek", "kol", "gun", "kural", "gurobi", "alns"]].copy()
        t["kol"], t["gun"] = t.kol.map(L["kol"]), t.gun.map(ad)
        for m in RENK:
            t[m] = t[m].map(fmt)
        t.columns = [L["t_olcek"], L["t_kol"], L["t_gun"]] + [L["m_" + m] for m in RENK]
        st.dataframe(t, hide_index=True, width="stretch")
    st.caption(L["kay"])

with s4:
    st.markdown(L["hak"])
