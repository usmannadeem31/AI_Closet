"""Local text-guided outfit visualization; preserve the reference face."""
import argparse
import json
import os
import re
from pathlib import Path
import time


def reference_canvas(assets):
    from PIL import Image, ImageDraw
    with Image.open(assets/'person.png') as source:
        reference = source.convert('RGB').resize((230, 307), Image.Resampling.LANCZOS)
    canvas = Image.new('RGB', (384, 512), reference.getpixel((0, 0)))
    canvas.paste(reference, (77, 8))
    for y in range(8,315):
        ImageDraw.Draw(canvas).line((0,y,76,y),fill=reference.getpixel((0,y-8)))
        ImageDraw.Draw(canvas).line((307,y,383,y),fill=reference.getpixel((229,y-8)))
    mask = Image.new('L', canvas.size, 255)
    # Preserve a fixed head/neck polygon; regenerate the body and background.
    ImageDraw.Draw(mask).polygon([(191,9),(216,14),(226,33),(223,62),(215,75),(216,85),(181,85),(181,73),(176,62),(174,35),(178,17)], fill=0)
    return canvas, mask


def main():
    p = argparse.ArgumentParser()
    for name in ('job','assets','cache'):
        p.add_argument('--'+name, required=True, type=Path)
    args = p.parse_args()
    os.environ['HF_HUB_OFFLINE']='1'
    os.environ['TRANSFORMERS_OFFLINE']='1'
    import torch
    from PIL import Image, ImageFilter, ImageChops
    from diffusers import StableDiffusionInpaintPipeline, UNet2DConditionModel, AutoencoderKL, DDIMScheduler
    from diffusers.pipelines.stable_diffusion.safety_checker import StableDiffusionSafetyChecker
    from transformers import CLIPTextModel, CLIPTokenizer, CLIPImageProcessor
    torch.set_num_threads(4)
    config=json.loads((args.cache/'tryon-models.json').read_text())
    outfit=json.loads((args.job/'job.json').read_text())['outfit']
    base=Path(config['base'])
    dtype=torch.float16
    started=time.perf_counter()
    local=dict(local_files_only=True)
    weights=dict(**local,torch_dtype=dtype,use_safetensors=True)
    pipe=StableDiffusionInpaintPipeline(
        unet=UNet2DConditionModel.from_pretrained(base/'unet',**weights),
        vae=AutoencoderKL.from_pretrained(config['vae'],**weights),
        text_encoder=CLIPTextModel.from_pretrained(base/'text_encoder',**weights),
        tokenizer=CLIPTokenizer.from_pretrained(base/'tokenizer',**local),
        scheduler=DDIMScheduler.from_pretrained(base/'scheduler',**local),
        safety_checker=StableDiffusionSafetyChecker.from_pretrained(base/'safety_checker',**weights),
        feature_extractor=CLIPImageProcessor.from_pretrained(base/'feature_extractor',**local))
    pipe.to('cuda')
    pipe.enable_vae_slicing()
    def garment(value):
        for old,new in [('tshirts','t-shirt'),('jackets','jacket'),('shirts','shirt'),('sweaters','sweater'),('sweatshirts','sweatshirt')]:
            value=re.sub(r'\b'+old+r'\b',new,value,flags=re.I)
        return value.lower()
    top=garment(outfit['top'])
    if ' with ' in top:
        inner,outer=top.split(' with ',1)
        top=outer+' worn over a '+inner
    bottom=garment(outfit['bottom'])
    shorts='shorts' in bottom
    prompt=('Full body photograph of one man wearing '+top+', '+bottom+', '+garment(outfit['shoes'])+'. '+
        ('Bare knees and bare lower legs. ' if shorts else '')+'Shoes visible, light gray studio background.')
    if len(pipe.tokenizer(prompt).input_ids)>pipe.tokenizer.model_max_length:
        raise ValueError('Outfit description is too long for the image model. Try simpler clothing names.')
    person,mask=reference_canvas(args.assets)
    print('MODEL_READY',flush=True)
    begin=time.perf_counter()
    output=pipe(prompt=prompt, image=person, mask_image=mask, width=384,height=512,
        negative_prompt='halo, glowing outline, cropped feet, extra limbs, distorted, blurry, text, watermark, nude, shirtless'+(', jeans, trousers, long pants' if shorts else ''),
        num_inference_steps=35,guidance_scale=7.5,
        generator=torch.Generator('cuda').manual_seed(42))
    if any(output.nsfw_content_detected or []):
        raise RuntimeError('The image model could not return a usable outfit preview.')
    blend=ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(3)),mask)
    result=Image.composite(output.images[0],person,blend)
    result.save(args.job/'result.png')
    stats=dict(model='Stable Diffusion 1.5 inpainting',generation_seconds=round(time.perf_counter()-begin,2),
        worker_seconds=round(time.perf_counter()-started,2),peak_allocated_mib=round(torch.cuda.max_memory_allocated()/1024**2),
        width=384,height=512,steps=35,seed=42,face_preserved=True,prompt=prompt)
    (args.job/'metrics.json').write_text(json.dumps(stats,indent=2))
    print(json.dumps(stats),flush=True)

if __name__=='__main__':main()
