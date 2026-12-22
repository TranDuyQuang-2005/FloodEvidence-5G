"""Load the pinned water model used by the official live inference worker."""
import torch

from common import B, R, j, sha
from water_model import FloodFPN


def model(key, device="cuda"):
    if key != "M2":
        raise ValueError(f"Unsupported live checkpoint: {key}")
    manifest = j(R / "protocol/RELEASE_INPUT_LOCK.json")
    path = B / manifest["checkpoint"]
    expected = next(item["sha256"] for item in manifest["files"]
                    if item["root"] == "workspace" and item["path"] == manifest["checkpoint"])
    digest = sha(path)
    if digest != expected:
        raise ValueError("The live checkpoint differs from the locked SHA-256.")
    weights = torch.load(path, map_location="cpu", weights_only=True)
    net = FloodFPN()
    net.load_state_dict(weights["model"], strict=True)
    return net.to(device).eval(), "A2", digest
