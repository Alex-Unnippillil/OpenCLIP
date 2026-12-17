"""Delayed imports keep CPU replay and model-free installs small."""

import os
from importlib.metadata import version

from packaging.specifiers import SpecifierSet
from PIL import Image

from . import PROMPTS, similarity


class OpenCLIP:
    def __init__(
        self,
        device="cuda",
        name="ViT-B-32",
        weights="openai",
        download=False,
        prompts=PROMPTS,
        naflex=False,
    ):
        if not download:
            # Hugging Face reads this setting at import time. Run provisioning separately.
            os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        if version("open_clip_torch") not in SpecifierSet(">=4.2.1,<5"):
            raise RuntimeError("Use open_clip_torch 4.2.1 or newer in the 4.x series")
        if version("torch") not in SpecifierSet(">=2.15,<2.16"):
            raise RuntimeError("This build requires torch 2.15.x")
        import open_clip
        import torch

        if device == "cuda":
            from ..doctor import check_target

            check_target(torch)
        if len(prompts) < 3:
            raise ValueError("Supply positive labels followed by two negative labels")
        self.torch, self.device, self.prompts = torch, device, prompts
        self.name, self.weights, self.naflex = name, weights, naflex
        self.model, _, self.transform = open_clip.create_model_and_transforms(
            name, pretrained=weights, device=device, weights_only=True, force_naflex_vision=naflex
        )
        self.model.eval()
        tokenizer = open_clip.get_tokenizer(name)
        with torch.inference_mode():
            tokens = tokenizer(list(prompts)).to(device)
            self.text = self.model.encode_text(tokens, normalize=True).float().cpu().numpy()

    def score(self, rgb):
        with self.torch.inference_mode():
            image = self.transform(Image.fromarray(rgb)).unsqueeze(0).to(self.device)
            embedding = self.model.encode_image(image, normalize=True)
            return similarity(embedding.float().cpu().numpy(), self.text, self.prompts)
