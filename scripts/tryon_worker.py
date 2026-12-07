"""Isolated CatVTON image worker. The web process never imports GPU libraries."""
import argparse
import json
import os
from pathlib import Path
import sys
import time


def garment_mask(assets, slot, size):
    from PIL import Image, ImageDraw
    if slot == 'top':
        with Image.open(assets/'upper-mask.png') as im:
            return im.convert('L').resize(size, Image.Resampling.NEAREST)
    # Pants region for person.png only; keep hands, face and background fixed.
    mask=Image.new('L',(768,1024),0)
    ImageDraw.Draw(mask).polygon([(273,612),(501,602),(536,734),(526,885),
        (517,1024),(207,1024),(222,908),(242,785),(258,689)],fill=255)
    return mask.resize(size,Image.Resampling.NEAREST)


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
    size = (768, 1024)
    with Image.open(args.assets / 'person.png') as im:
        person = im.convert('RGB').resize(size, Image.Resampling.LANCZOS)
    safety_flags = []
    original_check = pipe.run_safety_checker
    def checked(image):
        checked_image, flags = original_check(image)
        safety_flags.extend(flags or [])
        return checked_image, flags
    pipe.run_safety_checker = checked
    print('MODEL_READY', flush=True)
    inference_start = time.perf_counter()
    passes=[]
    if (args.job/'bottom.jpg').is_file():
        passes.append(('bottom',args.job/'bottom.jpg'))
    passes.append(('top',args.job/'garment.jpg'))
    result=person
    for slot,path in passes:
        mask=garment_mask(args.assets,slot,size)
        with Image.open(path) as im:
            garment=im.convert('RGB')
        print('GENERATING_'+slot.upper(),flush=True)
        generated=pipe(image=result,condition_image=garment,mask=mask,
            width=size[0],height=size[1],num_inference_steps=30,guidance_scale=2.5,
            generator=torch.Generator(device='cuda').manual_seed(42))[0]
        if generated.getextrema() == ((0,0),(0,0),(0,0)) or any(safety_flags):
            raise RuntimeError('The image model could not return a usable preview. Try another garment.')
        blend=ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(2)),mask)
        result=Image.composite(generated,result,blend)
    result.save(args.job / 'result.png')
    stats = dict(model='CatVTON mix-48k-1024', width=size[0], height=size[1], steps=30, seed=42,
        garment_passes=[slot for slot,_ in passes],
        generation_seconds=round(time.perf_counter()-inference_start, 2),
        worker_seconds=round(time.perf_counter()-started, 2),
        peak_allocated_mib=round(torch.cuda.max_memory_allocated()/1024**2),
        face_preserved=True)
    (args.job / 'metrics.json').write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats), flush=True)

if __name__ == '__main__':
    main()
