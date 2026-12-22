"""Before/after comparison of predicted road masks from two imagery dates.

Steps:
1. Co-register: Wayback releases can be offset by several metres (Esri quotes ~8 m accuracy), so the
   shift between the two images is estimated by phase correlation and the "before" layers are moved.
2. Pixel change: road probability that rose above / fell below the threshold, cleaned with a small
   morphological opening and a minimum blob size.
3. Road-by-road change: each OSM road segment is sampled every couple of pixels and classified by
   how much of it the model sees in each image:
     visible_both      seen in both dates
     newly_visible     seen now, not before    (new road, or tree/shadow cover that went away)
     no_longer_visible seen before, not now    (construction, works, cover, or a real loss: check it)
     not_detected      seen in neither         (narrow lanes under trees, or model misses)
   These are imagery observations, never statements that a road is open, closed or passable.

    python -m ml.change_detection --before data/ml/areas/x/before.png --after data/ml/areas/x/after.png \
        --checkpoint data/ml/checkpoints/unet.pt --out data/ml/areas/x
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ml import georef

COLORS = {"appeared": (34, 197, 94, 220), "disappeared": (244, 63, 94, 220)}
SEGMENT_STATUS = ("visible_both", "newly_visible", "no_longer_visible", "not_detected")


def _gray(rgb):
    return np.asarray(rgb, np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)


def estimate_shift(before_rgb, after_rgb, max_shift=16):
    """Integer (dy, dx) to move `before` onto `after`, by phase correlation of edge images."""
    from scipy import ndimage
    a = ndimage.sobel(_gray(before_rgb), 0) ** 2 + ndimage.sobel(_gray(before_rgb), 1) ** 2
    b = ndimage.sobel(_gray(after_rgb), 0) ** 2 + ndimage.sobel(_gray(after_rgb), 1) ** 2
    a, b = np.sqrt(a), np.sqrt(b)
    window = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1])).astype(np.float32)
    fa, fb = np.fft.fft2((a - a.mean()) * window), np.fft.fft2((b - b.mean()) * window)
    cross = fb * np.conj(fa)
    corr = np.fft.ifft2(cross / np.maximum(np.abs(cross), 1e-9)).real
    corr = np.fft.fftshift(corr)
    cy, cx = corr.shape[0] // 2, corr.shape[1] // 2
    win = corr[cy - max_shift:cy + max_shift + 1, cx - max_shift:cx + max_shift + 1]
    dy, dx = np.unravel_index(int(np.argmax(win)), win.shape)
    peak = float(win.max())
    return int(dy - max_shift), int(dx - max_shift), peak


def shift(array, dy, dx, fill=0):
    out = np.full_like(array, fill)
    h, w = array.shape[:2]
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = array[ys, xs]
    return out


def _clean(mask, min_pixels):
    from scipy import ndimage
    mask = ndimage.binary_opening(mask, iterations=1)
    labels, count = ndimage.label(mask)
    if not count:
        return mask
    sizes = ndimage.sum(mask, labels, range(1, count + 1))
    keep = np.zeros(count + 1, bool)
    keep[1:] = sizes >= min_pixels
    return keep[labels]


def pixel_change(before_prob, after_prob, threshold=0.5, margin=0.15, min_area_m2=150, pixel_m=1.2, valid=None):
    """Boolean maps of road that appeared / disappeared between the dates."""
    hi, lo = threshold, max(0.0, threshold - margin)
    min_pixels = max(4, int(min_area_m2 / (pixel_m ** 2)))
    appeared = _clean((after_prob >= hi) & (before_prob < lo), min_pixels)
    disappeared = _clean((before_prob >= hi) & (after_prob < lo), min_pixels)
    if valid is not None:
        appeared &= valid
        disappeared &= valid
    return appeared, disappeared


def segment_change(before_prob, after_prob, meta, segments, threshold=0.5, valid=None, step_px=2.0):
    """Classify road segments. `segments`: iterable of dicts with "coords" [(lon, lat), ...] (+ any keys to keep)."""
    from scipy import ndimage
    b = ndimage.maximum_filter(before_prob, size=3)
    a = ndimage.maximum_filter(after_prob, size=3)
    to_px = georef.lonlat_to_pixel(meta)
    h, w = before_prob.shape
    out = []
    for seg in segments:
        pts = np.array([to_px(lon, lat) for lon, lat in seg["coords"]], np.float32)
        if len(pts) < 2:
            continue
        samples = []
        for p, q in zip(pts[:-1], pts[1:]):
            n = max(1, int(np.hypot(*(q - p)) / step_px))
            samples.append(p + (q - p) * np.linspace(0, 1, n, endpoint=False)[:, None])
        samples = np.vstack(samples + [pts[-1:]])
        cols, rows = samples[:, 0].round().astype(int), samples[:, 1].round().astype(int)
        inside = (rows >= 0) & (rows < h) & (cols >= 0) & (cols < w)
        rows, cols = rows[inside], cols[inside]
        if valid is not None and len(rows):
            ok = valid[rows, cols]
            rows, cols = rows[ok], cols[ok]
        if len(rows) < 5:
            continue
        fb = float((b[rows, cols] >= threshold).mean())
        fa = float((a[rows, cols] >= threshold).mean())
        if fa >= 0.5 and fb >= 0.5:
            status = "visible_both"
        elif fa >= 0.5 and fb < 0.25:
            status = "newly_visible"
        elif fb >= 0.5 and fa < 0.25:
            status = "no_longer_visible"
        elif fa < 0.25 and fb < 0.25:
            status = "not_detected"
        else:
            status = "partial"
        out.append({**{k: v for k, v in seg.items() if k != "coords"}, "coords": seg["coords"],
                    "before_visible": round(fb, 3), "after_visible": round(fa, 3), "status": status})
    return out


def render(appeared, disappeared):
    rgba = np.zeros(appeared.shape + (4,), np.uint8)
    rgba[appeared] = COLORS["appeared"]
    rgba[disappeared] = COLORS["disappeared"]
    return Image.fromarray(rgba, "RGBA")


def compare(before_rgb, after_rgb, before_prob, after_prob, meta, threshold=0.5, segments=(), max_shift=16):
    """Full comparison on the after image's grid. Returns dict with arrays, stats and segment results."""
    dy, dx, peak = estimate_shift(before_rgb, after_rgb, max_shift)
    valid = shift(np.ones(before_prob.shape, bool), dy, dx, False)
    before_prob = shift(before_prob, dy, dx, 0.0)
    pixel_m = sum(georef.pixel_size_m(meta)) / 2
    appeared, disappeared = pixel_change(before_prob, after_prob, threshold, pixel_m=pixel_m, valid=valid)
    segs = segment_change(before_prob, after_prob, meta, segments, threshold, valid)
    counts = {s: sum(1 for x in segs if x["status"] == s) for s in SEGMENT_STATUS + ("partial",)}
    area = lambda m: round(float(m.sum()) * pixel_m ** 2)  # noqa: E731
    road_before = (before_prob >= threshold) & valid
    road_after = (after_prob >= threshold) & valid
    return {
        "registration": {"dy_px": dy, "dx_px": dx, "shift_m": round(float(np.hypot(dy, dx)) * pixel_m, 1), "peak": round(peak, 4),
                         "note": "The before image was shifted by this amount to line up with the after image."},
        "pixel_m": round(pixel_m, 3), "threshold": threshold,
        "road_area_m2": {"before": area(road_before), "after": area(road_after)},
        "appeared_m2": area(appeared), "disappeared_m2": area(disappeared),
        "segments": counts, "segment_results": segs,
        "arrays": {"appeared": appeared, "disappeared": disappeared, "before_prob": before_prob, "valid": valid},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", required=True, help="earlier georeferenced image (PNG + JSON)")
    parser.add_argument("--after", required=True, help="later image on the same grid")
    parser.add_argument("--checkpoint", default="data/ml/checkpoints/unet.pt")
    parser.add_argument("--out", required=True, help="output folder")
    args = parser.parse_args(argv)
    from ml import dataset
    from ml.model import load_model
    from ml.predict import predict
    before, meta_b = dataset.load_image(args.before)
    after, meta = dataset.load_image(args.after)
    if not georef.same_grid(meta_b, meta):
        print("The two images are not on the same pixel grid; export both with the same bbox and zoom.", file=sys.stderr)
        return 2
    model, info = load_model(args.checkpoint)
    threshold = info.get("threshold") or 0.5
    result = compare(before, after, predict(model, before, normalize=info.get("normalize")),
                     predict(model, after, normalize=info.get("normalize")), meta, threshold)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    render(result["arrays"]["appeared"], result["arrays"]["disappeared"]).save(out / "change.png")
    georef.write_metadata(out / "change.json", {**{k: meta[k] for k in ("crs", "bounds", "width", "height")},
                                                "schema": georef.SCHEMA, "kind": "road_change"})
    summary = {k: v for k, v in result.items() if k not in ("arrays", "segment_results")}
    (out / "change_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
