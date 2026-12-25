import json, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 8})
out = "paper/fig/"

# Training curve
d = json.load(open("data/ml/checkpoints/unet.metrics.json"))
c = d["curve"]; ep = [r["epoch"] for r in c]
fig, ax = plt.subplots(figsize=(3.4, 1.9), dpi=300)
ax.plot(ep, [r["loss"] for r in c], color="#1f4e9c", marker="o", ms=2.5, lw=1, label="Training loss (BCE + Dice)")
ax.set_xlabel("Epoch"); ax.set_ylabel("Loss", color="#1f4e9c")
ax2 = ax.twinx()
ax2.plot(ep, [r["val_relaxed_f1"] for r in c], color="#c2410c", marker="s", ms=2.5, lw=1, label="Validation relaxed F1")
ax2.set_ylabel("Relaxed F1", color="#c2410c")
ax2.axvline(14, color="gray", ls="--", lw=0.7); ax2.text(14.2, ax2.get_ylim()[0] + 0.01, "best", fontsize=7, color="gray")
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=6.5, loc="center right", frameon=False)
ax.spines["top"].set_visible(False); ax2.spines["top"].set_visible(False)
fig.tight_layout(); fig.savefig(out + "training_curve.png"); plt.close(fig)

# Case studies
cases = ["Case 1\nMahayogi Vemana Rd", "Case 2\nInner Ring Rd", "Case 3\nNakkhu Corridor"]
base, rer = [1.72, 1.10, 2.35], [2.66, 1.44, 2.84]
vb, va = [66, 55, 31], [51, 37, 25]
fig, (a, b) = plt.subplots(1, 2, figsize=(3.4, 1.9), dpi=300)
x = range(3); w = 0.38
a.bar([i - w/2 for i in x], base, w, color="#94a3b8", label="Baseline")
a.bar([i + w/2 for i in x], rer, w, color="#1f4e9c", label="Rerouted")
for i in x: a.text(i + w/2, rer[i] + 0.05, ["+55%","+32%","+21%"][i], ha="center", fontsize=6)
a.set_ylabel("Trip length (km)"); a.set_title("(a) Detour cost", fontsize=8)
b.bar([i - w/2 for i in x], vb, w, color="#94a3b8", label="Before")
b.bar([i + w/2 for i in x], va, w, color="#c2410c", label="After")
b.set_ylabel("Road visible to U-Net (%)"); b.set_title("(b) U-Net visibility", fontsize=8)
for ax in (a, b):
    ax.set_xticks(list(x)); ax.set_xticklabels(["C1", "C2", "C3"])
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    ax.legend(fontsize=6, frameon=False, loc="upper left", ncol=2)
a.set_ylim(0, 3.9); b.set_ylim(0, 95)
fig.tight_layout(); fig.savefig(out + "case_studies.png"); plt.close(fig)

# Architecture
fig, ax = plt.subplots(figsize=(7.0, 2.5), dpi=300); ax.axis("off"); ax.set_xlim(0, 100); ax.set_ylim(0, 36)
def box(x, y, w, h, t, fc="#eef2f8", ec="#1f4e9c", fs=7, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=0.8", fc=fc, ec=ec, lw=0.8))
    ax.text(x + w/2, y + h/2, t, ha="center", va="center", fontsize=fs, weight="bold" if bold else "normal")
def arr(x1, y1, x2, y2):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", lw=0.7, color="#333"))
ax.text(10, 34.5, "Client (browser / PWA)", ha="center", fontsize=7.5, weight="bold")
for i, t in enumerate(["Route planner &\nnavigation", "Incident reports", "City roads analyser", "Case studies, SOS,\nlocation sharing"]):
    box(1, 26 - i*8, 18, 5.5, t)
ax.text(46, 34.5, "Server (web_app.py, Python)", ha="center", fontsize=7.5, weight="bold")
box(27, 24.5, 18, 7, "Journey service\nOSRM → Valhalla →\noffline Dijkstra")
box(47, 24.5, 18, 7, "Route scoring\nreports + TomTom\nincident costs")
box(27, 13, 18, 7, "Network resilience\ntrip sampling, closure\ntests, bridges")
box(47, 13, 18, 7, "Area-analysis job\nroads, network,\nimagery, U-Net, change")
box(27, 2, 38, 6.5, "Storage: SQLite (reports, accounts, sessions)\narea results · OSM and tile cache")
ax.text(85, 34.5, "Data & models", ha="center", fontsize=7.5, weight="bold")
box(72, 25, 26, 6, "OpenStreetMap (Overpass)\nTomTom Traffic Incidents", fc="#fdf2e9", ec="#c2410c")
box(72, 15, 26, 6, "Esri World Imagery Wayback\n(dated captures, 2013–2026)", fc="#fdf2e9", ec="#c2410c")
box(72, 4, 26, 7, "U-Net (PyTorch, 1.8 M params)\nphase-correlation\nchange detection", fc="#fdf2e9", ec="#c2410c")
arr(19.5, 28.7, 26.5, 28); arr(19.5, 20.7, 26.5, 26); arr(19.5, 12.7, 26.5, 16.5); arr(19.5, 4.7, 26.5, 5)
arr(45.5, 28, 46.5, 28); arr(56, 24, 56, 20.5); arr(46.5, 16.5, 45.5, 16.5)
arr(65.5, 28, 71.5, 28); arr(65.5, 17, 71.5, 18); arr(65.5, 15, 71.5, 8)
fig.savefig(out + "architecture.png", bbox_inches="tight"); plt.close(fig)
print("ok")
