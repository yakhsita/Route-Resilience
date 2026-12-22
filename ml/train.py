"""Train the U-Net road segmenter on Bengaluru imagery with OpenStreetMap labels (CPU friendly).

    python -m ml.train                       # defaults below, about 15-25 minutes on a laptop CPU
    python -m ml.train --epochs 4 --samples 64 --areas koramangala --test-areas btm_layout   # quick smoke run

Data: for each area in ml.dataset.AREAS, the newest Esri Wayback mosaic (zoom 17, ~1.2 m/px) and OSM
roads drawn as labels (see ml/dataset.py). Split:
  * training   - each training area except its east 20 % strip, on the newest imagery and on the oldest
                 clear capture (2013-2016), both with today's OSM roads as labels
  * validation - those east strips (model selection and threshold choice)
  * test       - whole neighbourhoods never seen in training (ml.dataset.TEST_AREAS)
Metrics are measured against OSM-derived labels, so they report agreement with OpenStreetMap.

Writes data/ml/checkpoints/unet.pt (state_dict + config + normalisation + threshold + training record)
and data/ml/checkpoints/unet.metrics.json (per-epoch curve and test results). Both stay out of Git.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

from ml import dataset, evaluate, georef

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS = ROOT / "data" / "ml" / "checkpoints"


def _loss(logits, target, weight, pos_weight):
    import torch
    from torch.nn import functional as F
    bce = F.binary_cross_entropy_with_logits(logits, target, weight=weight, pos_weight=pos_weight)
    prob = torch.sigmoid(logits) * weight
    t = target * weight
    dice = 1 - (2 * (prob * t).sum() + 1) / (prob.sum() + t.sum() + 1)
    return bce + dice


def _strip(area, columns):
    c0, c1 = columns
    return area["image"][:, c0:c1], area["label"][:, c0:c1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--areas", nargs="*", default=[a for a in dataset.AREAS if a not in dataset.TEST_AREAS])
    parser.add_argument("--test-areas", nargs="*", default=list(dataset.TEST_AREAS))
    parser.add_argument("--epochs", type=int, default=14)
    parser.add_argument("--samples", type=int, default=256, help="random 256 px crops per epoch")
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--base", type=int, default=16, help="U-Net base channels")
    parser.add_argument("--lr", type=float, default=2e-3)
    parser.add_argument("--tolerance", type=int, default=3, help="relaxed-metric buffer, pixels")
    parser.add_argument("--out", default=str(CHECKPOINTS / "unet.pt"))
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--single-date", action="store_true", help="train on the newest imagery only (default: newest + oldest clear capture)")
    args = parser.parse_args(argv)

    import torch
    from torch.utils.data import DataLoader
    from ml.model import UNet
    from ml.predict import predict

    torch.manual_seed(args.seed)
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    started = time.time()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    log_path = out.with_suffix(".metrics.json")

    dates = [None] if args.single_date else [None, "older"]
    train_areas = [dataset.prepare_area(a, release=d) for a in args.areas for d in dates]
    test_areas = [dataset.prepare_area(a, release=d) for a in args.test_areas for d in dates]
    splits = [dataset.split_columns(a["image"].shape[1]) for a in train_areas]
    tiles = dataset.RoadTiles(train_areas, [s[0] for s in splits], samples=args.samples, seed=args.seed)
    loader = DataLoader(tiles, batch_size=args.batch, shuffle=False, num_workers=0)
    road = np.mean([(a["label"] > 127).mean() for a in train_areas])
    pos_weight = torch.tensor([min(4.0, (1 - road) / max(road, 1e-3))])

    model = UNet(base_channels=args.base)
    optimiser = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, max_lr=args.lr, total_steps=args.epochs * len(loader))
    normalize = {"mean": dataset.MEAN, "std": dataset.STD}
    record = {"status": "training", "started": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "epochs_planned": args.epochs, "curve": [],
              "data": {"train_areas": args.areas, "test_areas": args.test_areas,
                       "imagery": {a["name"]: a["info"].get("capture") for a in train_areas + test_areas},
                       "dates": "newest + oldest clear capture per area" if not args.single_date else "newest only",
                       "label_source": "OpenStreetMap roads drawn at class widths",
                       "split": "train: west 80 % of each training area; validation: east 20 % strip; test: separate neighbourhoods",
                       "pixel_m": round(sum(georef.pixel_size_m(train_areas[0]["meta"])) / 2, 3)}}
    best = (-1.0, None, 0)
    print(f"{sum(p.numel() for p in model.parameters()) / 1e6:.2f} M parameters, {len(train_areas)} training areas, "
          f"{args.epochs} epochs x {len(loader)} batches", flush=True)
    for epoch in range(1, args.epochs + 1):
        model.train()
        losses = []
        t0 = time.time()
        for x, y, w in loader:
            optimiser.zero_grad()
            loss = _loss(model(x), y, w, pos_weight)
            loss.backward()
            optimiser.step()
            schedule.step()
            losses.append(float(loss.detach()))
        model.eval()
        val = []
        for area, (_, cols) in zip(train_areas, splits):
            image, label = _strip(area, cols)
            val.append(evaluate.relaxed_metrics(predict(model, image, normalize=normalize) >= 0.5, label, args.tolerance)["f1"])
        score = float(np.mean(val))
        record["curve"].append({"epoch": epoch, "loss": round(float(np.mean(losses)), 4), "val_relaxed_f1": round(score, 4),
                                "seconds": round(time.time() - t0, 1)})
        print(f"epoch {epoch:2d}  loss {np.mean(losses):.4f}  val relaxed F1 {score:.3f}  ({time.time() - t0:.0f}s)", flush=True)
        if score > best[0]:
            best = (score, {k: v.detach().clone() for k, v in model.state_dict().items()}, epoch)
        log_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    model.load_state_dict(best[1])
    model.eval()
    val_prob = [predict(model, _strip(a, c)[0], normalize=normalize) for a, (_, c) in zip(train_areas, splits)]
    val_label = [_strip(a, c)[1] for a, (_, c) in zip(train_areas, splits)]
    threshold = evaluate.best_threshold(val_prob, val_label, tolerance_px=args.tolerance)
    test = {}
    for area in test_areas:
        prob = predict(model, area["image"], normalize=normalize)
        test[area["name"]] = evaluate._round(evaluate.evaluate(prob, area["label"], threshold, args.tolerance,
                                                               sum(georef.pixel_size_m(area["meta"])) / 2))
    def summarise(names):
        mean = lambda group, key: round(float(np.mean([test[n][group][key] for n in names])), 4)  # noqa: E731
        return {"pixel_iou": mean("pixel", "iou"), "pixel_f1": mean("pixel", "f1"), "relaxed_precision": mean("relaxed", "precision"),
                "relaxed_recall": mean("relaxed", "recall"), "relaxed_f1": mean("relaxed", "f1")}
    summary = summarise(list(test))
    by_date = {"newest": summarise([n for n in test if "@" not in n])}
    if not args.single_date:
        by_date["older"] = summarise([n for n in test if "@" in n])
    evaluation = {"measured_on": args.test_areas, "against": "OpenStreetMap-derived labels (agreement with OSM, not ground truth)",
                  "threshold": threshold, "tolerance_px": args.tolerance, "tolerance_m": round(args.tolerance * record["data"]["pixel_m"], 2),
                  "mean": summary, "by_date": by_date, "per_area": test,
                  "test_imagery": {a["name"]: a["info"].get("capture") for a in test_areas}}
    training = {"best_epoch": best[2], "val_relaxed_f1": round(best[0], 4), "epochs": args.epochs, "samples_per_epoch": args.samples,
                "batch": args.batch, "lr": args.lr, "seconds": round(time.time() - started), "device": "cpu", "seed": args.seed,
                **record["data"]}
    torch.save({"state_dict": model.state_dict(), "config": model.config, "normalize": normalize, "threshold": threshold,
                "training": training, "evaluation": evaluation}, out)
    record.update(status="done", finished=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                  training=training, evaluation=evaluation, checkpoint=str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out))
    log_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"best epoch {best[2]} (val relaxed F1 {best[0]:.3f}); threshold {threshold}")
    for date, values in by_date.items():
        print(f"test, {date} imagery (unseen areas, vs OSM labels): " + ", ".join(f"{k} {v:.3f}" for k, v in values.items()))
    print(f"saved {out} and {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
