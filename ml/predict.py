"""Run U-Net road segmentation on a georeferenced satellite image (CPU by default).

    python -m ml.predict                                   # paths from config (see doc/ml_integration.md)
    python -m ml.predict --image data/ml/imagery/source.png --checkpoint data/ml/checkpoints/unet.pt \
                       --out data/ml/predictions/road_mask.png --threshold 0.5 --device cpu

Writes:
  road_mask.png   single-channel, 0 = background, 255 = road (same pixel grid as the image)
  road_mask.json  same CRS/bounds as the image, plus model, checkpoint hash and threshold
  road_prob.png   optional (--save-prob): sigmoid probability scaled to 0..255

Evaluation metrics are NOT computed here. Add them to the JSON under "evaluation" only
from a held-out evaluation you actually ran.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ml import artifacts, georef


def tiles(size, tile, overlap):
    if size <= tile:
        return [0]
    step = tile - overlap
    starts = list(range(0, size - tile + 1, step))
    if starts[-1] != size - tile:
        starts.append(size - tile)
    return starts


def predict(model, rgb, tile=256, overlap=32, normalize=None, device="cpu", batch=4):
    """Sliding-window inference with linear blending in overlaps. rgb: HxWx3 uint8. Returns HxW float32 probability."""
    import torch
    h, w, _ = rgb.shape
    pad_h, pad_w = max(0, tile - h), max(0, tile - w)
    image = np.pad(rgb, ((0, pad_h), (0, pad_w), (0, 0)), mode="reflect") if (pad_h or pad_w) else rgb
    H, W, _ = image.shape
    x = image.astype(np.float32) / 255.0
    if normalize:
        x = (x - np.asarray(normalize["mean"], np.float32)) / np.asarray(normalize["std"], np.float32)
    tensor = torch.from_numpy(x.transpose(2, 0, 1).copy())
    ramp = np.minimum(np.arange(1, tile + 1), np.arange(tile, 0, -1)).astype(np.float32)
    weight = np.minimum.outer(ramp, ramp)
    weight /= weight.max()
    acc = np.zeros((H, W), np.float32)
    norm = np.zeros((H, W), np.float32)
    coords = [(r, c) for r in tiles(H, tile, overlap) for c in tiles(W, tile, overlap)]
    with torch.no_grad():
        for i in range(0, len(coords), batch):
            chunk = coords[i:i + batch]
            stack = torch.stack([tensor[:, r:r + tile, c:c + tile] for r, c in chunk]).to(device)
            out = model(stack)
            if isinstance(out, (list, tuple)):
                out = out[0]
            prob = torch.sigmoid(out[:, 0]).cpu().numpy()
            for (r, c), p in zip(chunk, prob):
                acc[r:r + tile, c:c + tile] += p * weight
                norm[r:r + tile, c:c + tile] += weight
    return (acc / np.maximum(norm, 1e-6))[:h, :w]


def main(argv=None):
    config = artifacts.load_config()
    paths = config.get("paths", {})
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", default=paths.get("image"))
    parser.add_argument("--image-metadata", default=None, help="defaults to the image's sidecar .json")
    parser.add_argument("--checkpoint", default=paths.get("checkpoint"))
    parser.add_argument("--out", default=paths.get("mask"))
    parser.add_argument("--threshold", type=float, default=None, help="default: checkpoint's threshold, else 0.5")
    parser.add_argument("--tile", type=int, default=256)
    parser.add_argument("--overlap", type=int, default=32)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--config", default=None, help='JSON architecture override, e.g. \'{"base_channels": 64}\'')
    parser.add_argument("--save-prob", action="store_true")
    args = parser.parse_args(argv)

    for label, value in (("image", args.image), ("checkpoint", args.checkpoint), ("output", args.out)):
        if not value:
            parser.error(f"No {label} path given and none configured.")
    image_path, ckpt_path, out_path = Path(args.image), Path(args.checkpoint), Path(args.out)
    missing = [str(p) for p in (image_path, ckpt_path) if not p.exists()]
    if missing:
        print("Missing: " + ", ".join(missing), file=sys.stderr)
        return 2
    meta = georef.read_metadata(image_path, args.image_metadata)

    from ml.model import load_model
    model, info = load_model(ckpt_path, args.device, json.loads(args.config) if args.config else None)
    threshold = args.threshold if args.threshold is not None else (info.get("threshold") or 0.5)
    with Image.open(image_path) as im:
        rgb = np.asarray(im.convert("RGB"))
    if (rgb.shape[1], rgb.shape[0]) != (meta["width"], meta["height"]):
        print(f"Image is {rgb.shape[1]}x{rgb.shape[0]} but metadata says {meta['width']}x{meta['height']}.", file=sys.stderr)
        return 2
    tile = info.get("fixed_tile") or args.tile
    if info.get("fixed_tile") and info["fixed_tile"] != args.tile:
        print(f"Exported model expects {tile}px tiles; using --tile {tile}.")
    prob = predict(model, rgb, tile, min(args.overlap, tile // 4), info.get("normalize"), args.device)
    mask = np.where(prob >= threshold, 255, 0).astype(np.uint8)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(mask, "L").save(out_path)
    if args.save_prob:
        Image.fromarray((prob * 255).round().astype(np.uint8), "L").save(out_path.with_name(out_path.stem.replace("mask", "prob") + ".png"))
    out_meta = {
        "schema": georef.SCHEMA, "kind": "predicted_road_mask",
        "crs": meta["crs"], "bounds": meta["bounds"], "width": meta["width"], "height": meta["height"],
        "image": artifacts._rel(image_path),
        "source": meta.get("source"),
        "model": {"architecture": "U-Net", "checkpoint": artifacts._rel(ckpt_path), "checkpoint_sha256": artifacts.sha256(ckpt_path),
                  "format": info["format"], "config": info["config"], "normalize": info.get("normalize"),
                  "threshold": threshold, "tile": tile, "overlap": args.overlap, "device": args.device},
        "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "evaluation": None,
        "caution": "Predicted road pixels are model output. They do not show whether a road is passable or closed.",
    }
    georef.write_metadata(out_path.with_suffix(".json"), out_meta)
    print(f"Wrote {out_path} ({(mask > 0).mean():.2%} road pixels) and {out_path.with_suffix('.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
