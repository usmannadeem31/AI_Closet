"""Isolated CatVTON image worker. The web process never imports GPU libraries."""
import argparse
import json
import os
from pathlib import Path
import sys
import time


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--job', required=True, type=Path)
    p.add_argument('--assets', required=True, type=Path)
    p.add_argument('--cache', required=True, type=Path)
    args = p.parse_args()
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    import torch
    from PIL import Image, ImageFilter, ImageChops
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA is unavailable in the try-on environment.')
    torch.set_num_threads(4)
    torch.manual_seed(42)
    torch.cuda.manual_seed_all(42)
    sys.path.insert(0, str(args.cache / 'CatVTON'))
    from model import pipeline as catvton
    from diffusers import AutoencoderKL
    config = json.loads((args.cache / 'tryon-models.json').read_text())
    # Upstream hard-codes a Hub name. Resolve it to our pinned, local VAE snapshot.
    class CachedVAE:
        @staticmethod
        def from_pretrained(_):
            return AutoencoderKL.from_pretrained(config['vae'], local_files_only=True, use_safetensors=True)
    catvton.AutoencoderKL = CachedVAE
    started = time.perf_counter()
    pipe = catvton.CatVTONPipeline(base_ckpt=config['base'], attn_ckpt=config['attention'],
        attn_ckpt_version='mix', weight_dtype=torch.bfloat16, device='cuda',
        skip_safety_check=False)
    pipe.vae.enable_slicing()
    pipe.vae.enable_tiling()
    size = (384, 512)
    with Image.open(args.assets / 'person.png') as im:
        person = im.convert('RGB').resize(size, Image.Resampling.LANCZOS)
    with Image.open(args.assets / 'upper-mask.png') as im:
        mask = im.convert('L').resize(size, Image.Resampling.NEAREST)
    with Image.open(args.job / 'garment.jpg') as im:
        garment = im.convert('RGB')
    safety_flags = []
    original_check = pipe.run_safety_checker
    def checked(image):
        checked_image, flags = original_check(image)
        safety_flags.extend(flags or [])
        return checked_image, flags
    pipe.run_safety_checker = checked
    print('MODEL_READY', flush=True)
    inference_start = time.perf_counter()
    result = pipe(image=person, condition_image=garment, mask=mask,
        width=size[0], height=size[1], num_inference_steps=30, guidance_scale=2.5,
        generator=torch.Generator(device='cuda').manual_seed(42))[0]
    # Keep the same face, pose and background outside the fixed shirt region.
    # Multiply by the hard mask so blur never changes pixels outside that region.
    if result.getextrema() == ((0, 0), (0, 0), (0, 0)):
        raise RuntimeError('The image model could not return a usable preview.')
    if any(safety_flags):
        raise RuntimeError('The image model could not return a usable preview. Try another garment.')
    blend = ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(2)), mask)
    result = Image.composite(result, person, blend)
    result.save(args.job / 'result.png')
    stats = dict(model='CatVTON mix-48k-1024', width=384, height=512, steps=30, seed=42,
        generation_seconds=round(time.perf_counter()-inference_start, 2),
        worker_seconds=round(time.perf_counter()-started, 2),
        peak_allocated_mib=round(torch.cuda.max_memory_allocated()/1024**2),
        face_preserved=True)
    (args.job / 'metrics.json').write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats), flush=True)

if __name__ == '__main__':
    main()
