"""Use only the provisioned file. Never resolve a pretrained tag at inference time."""

from PIL import Image

from . import PROMPTS, similarity
from .models import VISION, dependencies, resolve


class OpenCLIP:
    @classmethod
    def prepared(cls, home, key, device):
        data = resolve(home, key)
        return cls(device, *VISION[key], checkpoint=data["path"])

    def __init__(
        self,
        device="cuda",
        name="ViT-B-32",
        weights="openai",
        *,
        checkpoint,
        prompts=PROMPTS,
        naflex=False,
    ):
        if (name, weights) not in VISION.values():
            raise ValueError("Unregistered vision tower")
        if len(prompts) < 3:
            raise ValueError("Supply positive labels followed by two negative labels")
        open_clip, torch = dependencies(device)
        self.torch, self.device, self.prompts = torch, device, prompts
        self.name, self.weights, self.naflex = name, weights, naflex
        # A local checkpoint bypasses the pretrained tag's preprocessing overrides.
        cfg = open_clip.get_pretrained_cfg(name, weights)
        self.model, _, self.transform = open_clip.create_model_and_transforms(
            name,
            pretrained=str(checkpoint),
            device=device,
            weights_only=True,
            force_naflex_vision=naflex,
            force_quick_gelu=cfg.get("quick_gelu", False),
            image_mean=cfg["mean"],
            image_std=cfg["std"],
            image_interpolation=cfg["interpolation"],
            image_resize_mode=cfg["resize_mode"],
        )
        self.model.eval()
        tokenizer = open_clip.get_tokenizer(name)
        with torch.inference_mode():
            tokens = tokenizer(list(prompts)).to(device)
            self.text = self.model.encode_text(tokens, normalize=True).float().cpu().numpy()

    def encode_image(self, rgb):
        with self.torch.inference_mode():
            image = self.transform(Image.fromarray(rgb)).unsqueeze(0).to(self.device)
            embedding = self.model.encode_image(image, normalize=True)
            return embedding.float().cpu().numpy()

    def score(self, rgb):
        return similarity(self.encode_image(rgb), self.text, self.prompts)
