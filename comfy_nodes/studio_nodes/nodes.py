"""ComfyUI node wrappers. ComfyUI provides torch and numpy at runtime."""

from __future__ import annotations

import numpy as np
import torch
from PIL import Image

from .watermark import POSITIONS, apply_watermark


class StudioWatermark:
    """Stamp drafts so AI output is never mistaken for approved final art."""

    CATEGORY = "studio"
    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    DESCRIPTION = "Adds a semi-transparent text watermark (e.g. INTERNAL DRAFT) to every image in the batch."

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "text": ("STRING", {"default": "INTERNAL DRAFT"}),
                "opacity": ("FLOAT", {"default": 0.35, "min": 0.0, "max": 1.0, "step": 0.05}),
                "position": (list(POSITIONS), {"default": "bottom-right"}),
            }
        }

    def run(self, images, text, opacity, position):
        # ComfyUI IMAGE = float tensor [batch, height, width, channels] in 0..1
        out = []
        for frame in images:
            arr = (frame.cpu().numpy() * 255.0).clip(0, 255).astype(np.uint8)
            marked = apply_watermark(Image.fromarray(arr), text, opacity, position).convert("RGB")
            out.append(torch.from_numpy(np.asarray(marked).astype(np.float32) / 255.0))
        return (torch.stack(out).to(images.device),)


NODE_CLASS_MAPPINGS = {"StudioWatermark": StudioWatermark}
NODE_DISPLAY_NAME_MAPPINGS = {"StudioWatermark": "Studio: Draft Watermark"}
