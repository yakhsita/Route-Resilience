"""Lightweight U-Net for binary road segmentation (PyTorch).

This is the reference architecture for the project's road-mask pipeline. A
state_dict checkpoint trained elsewhere loads here only if its layer names and
shapes match. If the training code used a different U-Net, save the whole model
so this class is not needed:

  PyTorch 2.x:  torch.export.save(torch.export.export(model.eval(), (torch.zeros(1, 3, 256, 256),),
                    dynamic_shapes=({0: torch.export.Dim("batch")},)), "unet.pt2")
  older PyTorch (TorchScript): torch.jit.script(model).save("unet.pt")

(PyTorch 2.16 removed TorchScript; exported programs are the replacement.)
"""
import torch
from torch import nn
from torch.nn import functional as F

DEFAULT_CONFIG = {"in_channels": 3, "out_channels": 1, "base_channels": 32, "depth": 4, "bilinear": True}


class DoubleConv(nn.Sequential):
    def __init__(self, cin, cout):
        super().__init__(
            nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
            nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        )


class UNet(nn.Module):
    """Encoder-decoder with skip connections. Output: one logit per pixel (apply sigmoid for probability)."""

    def __init__(self, in_channels=3, out_channels=1, base_channels=32, depth=4, bilinear=True):
        super().__init__()
        self.config = {"in_channels": in_channels, "out_channels": out_channels,
                       "base_channels": base_channels, "depth": depth, "bilinear": bilinear}
        widths = [base_channels * 2 ** i for i in range(depth + 1)]
        self.inc = DoubleConv(in_channels, widths[0])
        self.down = nn.ModuleList(DoubleConv(widths[i], widths[i + 1]) for i in range(depth))
        self.bilinear = bilinear
        self.up = nn.ModuleList()
        self.dec = nn.ModuleList()
        for i in reversed(range(depth)):
            if bilinear:
                self.up.append(nn.Conv2d(widths[i + 1], widths[i], 1))
            else:
                self.up.append(nn.ConvTranspose2d(widths[i + 1], widths[i], 2, stride=2))
            self.dec.append(DoubleConv(widths[i] * 2, widths[i]))
        self.head = nn.Conv2d(widths[0], out_channels, 1)

    def forward(self, x):
        skips = [self.inc(x)]
        for block in self.down:
            skips.append(block(F.max_pool2d(skips[-1], 2)))
        y = skips.pop()
        for up, dec in zip(self.up, self.dec):
            skip = skips.pop()
            if self.bilinear:
                y = up(F.interpolate(y, size=skip.shape[-2:], mode="bilinear", align_corners=False))
            else:
                y = up(y)
                y = F.pad(y, [0, skip.shape[-1] - y.shape[-1], 0, skip.shape[-2] - y.shape[-2]])
            y = dec(torch.cat([skip, y], dim=1))
        return self.head(y)


def load_model(checkpoint_path, device="cpu", config_override=None):
    """Load an exported program (.pt2), a TorchScript model or a state_dict checkpoint. Returns (model, info).

    Accepted state_dict layouts: the dict itself, or {"state_dict"|"model_state_dict"|"model": ...}
    with optional {"config": {...}, "normalize": {"mean": [...], "std": [...]}, "threshold": 0.5}.
    """
    info = {"format": None, "config": None, "normalize": None, "threshold": None, "fixed_tile": None}
    path = str(checkpoint_path)
    if path.endswith(".pt2") and hasattr(torch, "export"):
        program = torch.export.load(path)
        shape = next((tuple(n.meta["val"].shape) for n in program.graph.nodes if n.op == "placeholder" and n.name not in program.graph_signature.inputs_to_parameters and n.name not in program.graph_signature.inputs_to_buffers), None)
        info.update(format="torch.export", fixed_tile=shape[-1] if shape and isinstance(shape[-1], int) else None)
        return program.module().to(device), info
    if hasattr(torch.jit, "load"):
        try:
            model = torch.jit.load(path, map_location=device)
            info["format"] = "torchscript"
            return model.eval(), info
        except (RuntimeError, ValueError):
            pass  # not TorchScript; try a plain checkpoint
    try:
        payload = torch.load(path, map_location=device, weights_only=True)
    except Exception as error:  # torch raises UnpicklingError, RuntimeError, ... for foreign formats
        raise ValueError(f"Cannot read checkpoint {path}: {error}. Expected a state_dict (.pt/.pth), "
                         "a torch.export program (.pt2) or, on older PyTorch, TorchScript.") from error
    payload = torch.load(str(checkpoint_path), map_location=device, weights_only=True)
    if not isinstance(payload, dict):
        raise ValueError("Checkpoint is neither TorchScript nor a state_dict dictionary.")
    state = next((payload[k] for k in ("state_dict", "model_state_dict", "model") if isinstance(payload.get(k), dict)), payload)
    state = {k.removeprefix("module."): v for k, v in state.items()}
    config = {**DEFAULT_CONFIG, **(payload.get("config") or {}), **(config_override or {})}
    model = UNet(**{k: config[k] for k in DEFAULT_CONFIG})
    try:
        missing, unexpected = model.load_state_dict(state, strict=False)
    except RuntimeError as error:  # tensor shape mismatch: different base_channels/depth
        first = next((line.strip() for line in str(error).splitlines() if "size mismatch" in line), str(error)[:200])
        raise ValueError(f"Checkpoint layer shapes do not match ml/model.py with config {config}: {first} "
                         "Pass the training config with --config, or save the model with torch.export (.pt2).") from error
    if missing or unexpected:
        raise ValueError(
            "Checkpoint does not match ml/model.py (missing {} keys, unexpected {} keys, e.g. {}). "
            "Pass the training config with --config, or save the trained model with torch.export (.pt2).".format(
                len(missing), len(unexpected), (list(missing) + list(unexpected))[:3]))
    model.to(device).eval()
    info.update(format="state_dict", config=config, normalize=payload.get("normalize"), threshold=payload.get("threshold"))
    return model, info
