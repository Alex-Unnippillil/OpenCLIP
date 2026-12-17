"""A caller-supplied, local NaFlex CLAP model can score timestamped audio windows."""

from . import similarity


class NaFlexCLAP:
    """Use the OpenCLIP 4.x evaluation transform factory and normalized embeddings.

    audio_at(seconds) returns (mono_float_tensor, sample_rate) or None. Supply
    pre-tokenized prompts to keep model and tokenizer provisioning out of capture.
    """

    def __init__(self, model, transform_factory, tokens, prompts, audio_at, device="cpu"):
        import torch

        if len(prompts) < 3:
            raise ValueError("Expected a positive prompt and two negative prompts")
        self.model = model.to(device).eval()
        self.torch = torch
        self.device = device
        self.patchify = transform_factory(max_seq_len=model.audio.cfg.audio_seq_len)
        self.audio_at, self.prompts = audio_at, prompts
        with torch.inference_mode():
            self.text = model.encode_text(tokens.to(device), normalize=True).float().cpu().numpy()

    def __call__(self, frame):
        waveform = self.audio_at(frame.time)
        if waveform is None:
            return None
        with self.torch.inference_mode():
            patches = self.patchify(waveform)
            batch = {
                k: patches[k].unsqueeze(0).to(self.device)
                for k in ("patches", "patch_coord", "patch_valid")
            }
            vector = self.model.encode_audio(batch, normalize=True).float().cpu().numpy()
            return similarity(vector, self.text, self.prompts)[0]
