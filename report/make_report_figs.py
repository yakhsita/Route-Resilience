import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"]})
out = "report/fig/"
# grey/black diagrams for the printed report
BL, OR = ("#f2f2f2", "#404040"), ("#d9d9d9", "#1a1a1a")

def box(ax, cx, cy, w, h, t, col=BL, fs=10):
    ax.add_patch(FancyBboxPatch((cx - w/2, cy - h/2), w, h, boxstyle="round,pad=0.02,rounding_size=0.15", fc=col[0], ec=col[1], lw=1))
    ax.text(cx, cy, t, ha="center", va="center", fontsize=fs)
def diamond(ax, cx, cy, w, h, t, fs=10):
    ax.add_patch(Polygon([(cx, cy + h/2), (cx + w/2, cy), (cx, cy - h/2), (cx - w/2, cy)], fc="#ffffff", ec="#1a1a1a", lw=1))
    ax.text(cx, cy, t, ha="center", va="center", fontsize=fs)
def arr(ax, x1, y1, x2, y2, label=None, side="right"):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", lw=0.9, color="#333"))
    if label:
        ax.text((x1 + x2)/2 + (0.12 if side == "right" else -0.12), (y1 + y2)/2, label, fontsize=9, ha="left" if side == "right" else "right", va="center", style="italic")

# 1. Route planning flowchart
fig, ax = plt.subplots(figsize=(6.2, 8.2), dpi=250); ax.axis("off"); ax.set_xlim(0, 10); ax.set_ylim(0, 14)
box(ax, 5, 13.3, 6.4, 0.8, "Start: user enters start, destination and mode")
box(ax, 5, 12.0, 6.4, 0.8, "Geocode places (Photon or offline list)")
diamond(ax, 5, 10.6, 4.2, 1.3, "Online routing\nservice reachable?")
box(ax, 2.3, 9.0, 3.6, 0.9, "Get alternatives from\nOSRM (or Valhalla)")
box(ax, 7.7, 9.0, 3.6, 0.9, "Dijkstra on offline\nBengaluru main roads")
box(ax, 5, 7.6, 6.4, 0.8, "Match routes to open reports and TomTom incidents")
diamond(ax, 5, 6.2, 4.2, 1.3, "Preferred route crosses\na hazard or closure?")
box(ax, 8.2, 4.8, 3.4, 0.9, "Request detour with\navoidance polygons")
box(ax, 5, 3.6, 6.4, 0.8, "Rank: closures first, then length + incident cost")
box(ax, 5, 2.4, 6.4, 0.8, "Show route, before/after maps, route analysis")
box(ax, 5, 1.1, 6.4, 0.9, "Navigate: re-plan every 50 m and when\nlive incidents change (checked each minute)", col=OR)
arr(ax, 5, 12.9, 5, 12.4); arr(ax, 5, 11.6, 5, 11.25)
arr(ax, 3.3, 10.3, 2.3, 9.45, "yes", "left"); arr(ax, 6.7, 10.3, 7.7, 9.45, "no")
arr(ax, 2.3, 8.55, 4.0, 8.0); arr(ax, 7.7, 8.55, 6.0, 8.0)
arr(ax, 5, 7.2, 5, 6.85); arr(ax, 6.6, 5.85, 8.2, 5.25, "yes"); arr(ax, 5, 5.55, 5, 4.0, "no", "left")
arr(ax, 8.2, 4.35, 7.6, 4.0); arr(ax, 5, 3.2, 5, 2.8); arr(ax, 5, 2.0, 5, 1.55)
fig.savefig(out + "route_flow.png", bbox_inches="tight"); plt.close(fig)

# 2. Area analysis pipeline
fig, ax = plt.subplots(figsize=(7.4, 2.6), dpi=250); ax.axis("off"); ax.set_xlim(0, 20); ax.set_ylim(0, 6)
steps = [("1. Roads", "Overpass download\n+ 500 m buffer,\ncached"), ("2. Network", "160 trips, closure\ntests, single points\nof failure"),
         ("3. Imagery", "Esri Wayback: newest\n& oldest clear capture,\ncloud screening"), ("4. U-Net", "road masks on both\ndates, agreement\nwith OSM"),
         ("5. Change", "phase-correlation\nalignment, per-road\nvisibility labels")]
for i, (h, t) in enumerate(steps):
    cx = 2 + i*4
    box(ax, cx, 3.9, 3.3, 1.0, h, col=BL if i < 2 else OR, fs=11)
    ax.text(cx, 2.1, t, ha="center", va="center", fontsize=9)
    if i < 4: arr(ax, cx + 1.7, 3.9, cx + 2.3, 3.9)
ax.text(10, 0.4, "Results saved to data/areas/<id>/ and reused by the route planner and case studies", ha="center", fontsize=9, style="italic")
fig.savefig(out + "area_pipeline.png", bbox_inches="tight"); plt.close(fig)

# 3. U-Net architecture
fig, ax = plt.subplots(figsize=(7.0, 3.6), dpi=250); ax.axis("off"); ax.set_xlim(0, 20); ax.set_ylim(0, 10)
ch = [16, 32, 64, 128]
for i, c in enumerate(ch):
    y = 8.2 - i*1.9; h = 1.3
    box(ax, 3 + i*1.5, y, 2.4, h, f"Conv×2\n{c} ch", fs=9)
    box(ax, 17 - i*1.5, y, 2.4, h, f"Conv×2\n{c} ch", col=OR, fs=9)
    ax.annotate("", (15.8 - i*1.5, y), (4.2 + i*1.5, y), arrowprops=dict(arrowstyle="-|>", lw=0.7, color="#666", ls="--"))
    if i < 3:
        arr(ax, 3 + i*1.5, y - h/2, 3 + (i+1)*1.5, y - 1.9 + h/2); ax.text(3.2 + i*1.5 + 0.9, y - 0.95, "max-pool", fontsize=7)
        arr(ax, 17 - (i+1)*1.5, y - 1.9 + h/2, 17 - i*1.5, y - h/2); ax.text(17 - (i+1)*1.5 - 0.2, y - 0.95, "up-sample", fontsize=7, ha="right")
box(ax, 10, 0.6, 3.8, 1.0, "Bottleneck 256 ch", fs=9)
arr(ax, 7.5, 2.5 - 0.65, 8.5, 0.9); arr(ax, 11.5, 0.9, 12.5, 2.5 - 0.65)
ax.text(0.3, 9.6, "Input: 256×256 RGB tile", fontsize=9); ax.text(19.7, 9.6, "Output: road probability (1 logit)", fontsize=9, ha="right")
ax.text(10, 9.6, "skip connections (dashed)", fontsize=8, ha="center", style="italic", color="#555")
fig.savefig(out + "unet.png", bbox_inches="tight"); plt.close(fig)
# 4. System architecture (grey copy of the paper's figure)
fig, ax = plt.subplots(figsize=(7.0, 2.5), dpi=300); ax.axis("off"); ax.set_xlim(0, 100); ax.set_ylim(0, 36)
def abox(x, y, w, h, t, col=BL, fs=7):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=0.8", fc=col[0], ec=col[1], lw=0.8))
    ax.text(x + w/2, y + h/2, t, ha="center", va="center", fontsize=fs)
def aarr(x1, y1, x2, y2):
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", lw=0.7, color="#333"))
ax.text(10, 34.5, "Client (browser / PWA)", ha="center", fontsize=7.5, weight="bold")
for i, t in enumerate(["Route planner &\nnavigation", "Incident reports", "City roads analyser", "Case studies, SOS,\nlocation sharing"]):
    abox(1, 26 - i*8, 18, 5.5, t)
ax.text(46, 34.5, "Server (web_app.py, Python)", ha="center", fontsize=7.5, weight="bold")
abox(27, 24.5, 18, 7, "Journey service\nOSRM → Valhalla →\noffline Dijkstra")
abox(47, 24.5, 18, 7, "Route scoring\nreports + TomTom\nincident costs")
abox(27, 13, 18, 7, "Network resilience\ntrip sampling, closure\ntests, bridges")
abox(47, 13, 18, 7, "Area-analysis job\nroads, network,\nimagery, U-Net, change")
abox(27, 2, 38, 6.5, "Storage: SQLite (reports, accounts, sessions)\narea results · OSM and tile cache")
ax.text(85, 34.5, "Data & models", ha="center", fontsize=7.5, weight="bold")
abox(72, 25, 26, 6, "OpenStreetMap (Overpass)\nTomTom Traffic Incidents", col=OR)
abox(72, 15, 26, 6, "Esri World Imagery Wayback\n(dated captures, 2013–2026)", col=OR)
abox(72, 4, 26, 7, "U-Net (PyTorch, 1.8 M params)\nphase-correlation\nchange detection", col=OR)
aarr(19.5, 28.7, 26.5, 28); aarr(19.5, 20.7, 26.5, 26); aarr(19.5, 12.7, 26.5, 16.5); aarr(19.5, 4.7, 26.5, 5)
aarr(45.5, 28, 46.5, 28); aarr(56, 24, 56, 20.5); aarr(46.5, 16.5, 45.5, 16.5)
aarr(65.5, 28, 71.5, 28); aarr(65.5, 17, 71.5, 18); aarr(65.5, 15, 71.5, 8)
fig.savefig(out + "architecture.png", bbox_inches="tight"); plt.close(fig)
print("ok")
