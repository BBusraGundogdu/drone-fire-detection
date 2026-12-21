# -*- coding: utf-8 -*-
"""Şekil 1: 340 hücrelik risk haritası, istasyonlar, 44/110 alt alanları ve Voronoi bölgeleri."""
import math, os, sys
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.collections import PatchCollection
from matplotlib.lines import Line2D
from shapely.geometry import Polygon as SPoly
from shapely.ops import unary_union

D = os.path.dirname(os.path.abspath(__file__)) + os.sep
sys.path.insert(0, D)
import proje_ayarlari as PA

df = pd.read_csv(D + "risk_340_yeni.csv")
ids44 = set(pd.read_csv(D + "risk_44_yeni.csv").id)
ids110 = set(pd.read_csv(D + "risk_110_yeni.csv").id)

lat0, lon0 = df.Latitude.mean(), df.Longitude.mean()
MLON = 111_000 * math.cos(math.radians(lat0))
def xy(lat, lon):
    return (lon - lon0) * MLON, (lat - lat0) * 111_000

APO = 58.9                     # iç yarıçap (m)
R = APO / math.cos(math.radians(30))
def hexagon(cx, cy):           # sivri tepeli altıgen
    return [(cx + R * math.cos(math.radians(a)), cy + R * math.sin(math.radians(a)))
            for a in range(30, 390, 60)]

df["x"], df["y"] = zip(*[xy(a, b) for a, b in zip(df.Latitude, df.Longitude)])
st = [(s["id"], *xy(s["lat"], s["lon"]), s["color"]) for s in PA.STATIONS]
def zone(x, y):
    return min(st, key=lambda s: (s[1] - x) ** 2 + (s[2] - y) ** 2)[0]
df["zone"] = [zone(a, b) for a, b in zip(df.x, df.y)]
print(df.zone.value_counts().to_dict())

polys = {r.id: hexagon(r.x, r.y) for r in df.itertuples()}

def outline(ax, ids, **kw):
    u = unary_union([SPoly(polys[i]).buffer(0.5) for i in ids])
    geoms = getattr(u, "geoms", [u])
    for g in geoms:
        xs, ys = g.exterior.xy
        ax.plot(xs, ys, **kw)

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.9), dpi=300)

# (a) risk haritası
ax = axs[0]
cmap = plt.get_cmap("YlOrRd")
pc = PatchCollection([Polygon(polys[i]) for i in df.id], cmap=cmap,
                     edgecolor="white", linewidth=0.3)
pc.set_array(df.TOPLAM_RISK.values); pc.set_clim(1, 8)
ax.add_collection(pc)
outline(ax, ids110, color="#1f3b73", lw=1.4, ls="--")
outline(ax, ids44, color="black", lw=1.6)
for sid, x, y, c in st:
    ax.plot(x, y, marker="*", ms=13, color="#1f77b4", mec="white", mew=0.8, zorder=5)
    ax.annotate(sid, (x, y), xytext=(5, 5), textcoords="offset points", fontsize=8,
                fontweight="bold", color="#1f3b73", zorder=6)
cb = fig.colorbar(pc, ax=ax, fraction=0.04, pad=0.02)
cb.set_label("Toplam risk puanı (1–10)", fontsize=8); cb.ax.tick_params(labelsize=7)
ax.legend(handles=[
    Line2D([], [], marker="*", ls="", ms=10, color="#1f77b4", label="Şarj istasyonu"),
    Line2D([], [], color="black", lw=1.6, label="44 hücre"),
    Line2D([], [], color="#1f3b73", lw=1.4, ls="--", label="110 hücre")],
    loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=3, fontsize=7, frameon=False, handlelength=1.6, columnspacing=1.0)
ax.set_title("(a) Risk haritası ve çalışma ölçekleri", fontsize=9)

# (b) Voronoi bölgeleri
ax = axs[1]
col = {sid: c for sid, _, _, c in st}
pc2 = PatchCollection([Polygon(polys[i]) for i in df.id],
                      facecolor=[col[z] for z in df.zone], edgecolor="white",
                      linewidth=0.3, alpha=0.75)
ax.add_collection(pc2)
cnt = df.zone.value_counts()
for sid, x, y, c in st:
    ax.plot(x, y, marker="*", ms=13, color="white", mec="black", mew=0.8, zorder=5)
    ax.annotate(f"{sid} ({cnt[sid]} hücre)", (x, y), xytext=(6, -12), textcoords="offset points",
                fontsize=7.5, fontweight="bold", zorder=6,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
ax.set_title("(b) 340 hücre için istasyon bölgeleri", fontsize=9)

for ax in axs:
    ax.set_aspect("equal"); ax.autoscale_view()
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_visible(False)
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    # ölçek çubuğu (500 m) ve kuzey oku
    bx, by = x1 - 520, y0 - 70
    ax.set_ylim(y0 - 110, y1)
    ax.plot([bx, bx + 500], [by, by], color="black", lw=2)
    ax.text(bx + 250, by + 30, "500 m", ha="center", fontsize=7)
    ax.annotate("K", xy=(x1 - 40, y1 - 60), xytext=(x1 - 40, y1 - 260), ha="center",
                fontsize=8, fontweight="bold",
                arrowprops=dict(arrowstyle="-|>", color="black", lw=1.2))

fig.tight_layout()
os.makedirs(D + "sekiller", exist_ok=True)
fig.savefig(D + "sekiller/risk_haritasi_istasyonlar.png", dpi=300)
print("ok")
