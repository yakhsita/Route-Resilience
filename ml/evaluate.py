"""Evaluation metrics for predicted road masks.

* Pixel metrics: precision, recall, F1, IoU against a label mask.
* Relaxed (buffered) precision/recall, standard for road extraction since Mnih & Hinton (2010):
  a predicted road pixel counts as correct if a label road pixel lies within `tolerance_px`, and vice versa.
  This absorbs the few-metre offsets between OSM centrelines and imagery.

When the label is drawn from OpenStreetMap the numbers measure *agreement with OSM*, not ground truth:
OSM misses some lanes and the drawn widths are estimates.

    python -m ml.evaluate --pred data/ml/predictions/road_mask.png --label data/ml/training/btm_layout/label.png
    python -m ml.evaluate --checkpoint data/ml/checkpoints/unet.pt --areas btm_layout basavanagudi
"""
import argparse
import json
import sys

import numpy as np


def _binary(mask):
    mask = np.asarray(mask)
    return mask > (127 if mask.dtype == np.uint8 else 0.5)


def pixel_metrics(pred, label, valid=None):
    p, t = _binary(pred), _binary(label)
    if valid is not None:
        p, t = p[valid], t[valid]
    tp = int(np.count_nonzero(p & t))
    fp = int(np.count_nonzero(p & ~t))
    fn = int(np.count_nonzero(~p & t))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    iou = tp / (tp + fp + fn) if tp + fp + fn else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "iou": iou, "tp": tp, "fp": fp, "fn": fn}


def relaxed_metrics(pred, label, tolerance_px=3):
    from scipy import ndimage
    p, t = _binary(pred), _binary(label)
    near_t = ndimage.binary_dilation(t, iterations=tolerance_px) if tolerance_px else t
    near_p = ndimage.binary_dilation(p, iterations=tolerance_px) if tolerance_px else p
    precision = float(np.count_nonzero(p & near_t) / max(1, np.count_nonzero(p)))
    recall = float(np.count_nonzero(t & near_p) / max(1, np.count_nonzero(t)))
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "tolerance_px": tolerance_px}


def evaluate(prob_or_mask, label, threshold=0.5, tolerance_px=3, pixel_m=None):
    """All metrics for one image. prob_or_mask: float probabilities (0..1) or a uint8 mask."""
    arr = np.asarray(prob_or_mask)
    pred = arr >= threshold if arr.dtype != np.uint8 else arr > 127
    out = {"pixel": pixel_metrics(pred, label), "relaxed": relaxed_metrics(pred, label, tolerance_px),
           "threshold": threshold, "pixels": int(pred.size),
           "predicted_road_fraction": float(pred.mean()), "label_road_fraction": float(_binary(label).mean())}
    if pixel_m:
        out["relaxed"]["tolerance_m"] = round(tolerance_px * pixel_m, 2)
    return out


def best_threshold(probs, labels, candidates=np.arange(0.2, 0.81, 0.05), tolerance_px=3):
    """Threshold with the best pooled relaxed F1 over validation images (never choose it on test areas)."""
    from scipy import ndimage
    if not isinstance(probs, (list, tuple)):
        probs, labels = [probs], [labels]
    truth = [_binary(l) for l in labels]
    near_truth = [ndimage.binary_dilation(t, iterations=tolerance_px) for t in truth]
    best = (-1.0, 0.5)
    for threshold in candidates:
        hit_p = n_p = hit_t = n_t = 0
        for prob, t, nt in zip(probs, truth, near_truth):
            pred = prob >= threshold
            near_pred = ndimage.binary_dilation(pred, iterations=tolerance_px)
            hit_p += np.count_nonzero(pred & nt); n_p += np.count_nonzero(pred)
            hit_t += np.count_nonzero(t & near_pred); n_t += np.count_nonzero(t)
        precision, recall = hit_p / max(1, n_p), hit_t / max(1, n_t)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        best = max(best, (f1, round(float(threshold), 2)))
    return best[1]


def _round(value):
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    return round(value, 4) if isinstance(value, float) else value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pred", help="predicted mask PNG (0/255)")
    parser.add_argument("--label", help="label mask PNG (0/255) on the same grid")
    parser.add_argument("--checkpoint", help="evaluate a checkpoint on prepared areas instead")
    parser.add_argument("--areas", nargs="*", default=None, help="areas from ml.dataset.AREAS (default: the test areas)")
    parser.add_argument("--tolerance", type=int, default=3, help="relaxed-metric buffer in pixels")
    args = parser.parse_args(argv)
    from ml import dataset, georef
    if args.pred and args.label:
        result = evaluate(dataset.load_mask(args.pred), dataset.load_mask(args.label), tolerance_px=args.tolerance)
    elif args.checkpoint:
        from ml.model import load_model
        from ml.predict import predict
        model, info = load_model(args.checkpoint)
        threshold = info.get("threshold") or 0.5
        result = {}
        for name in args.areas or dataset.TEST_AREAS:
            area = dataset.prepare_area(name)
            prob = predict(model, area["image"], normalize=info.get("normalize"))
            result[name] = evaluate(prob, area["label"], threshold, args.tolerance, sum(georef.pixel_size_m(area["meta"])) / 2)
    else:
        parser.error("give --pred and --label, or --checkpoint")
    print(json.dumps(_round(result), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
