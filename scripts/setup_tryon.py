"""Install the isolated CatVTON runtime and download pinned, local model weights."""
import argparse
import json
from pathlib import Path
import site
import subprocess
import sys

SOURCE_REV='7818397f25613beedb3d861a34769f607cfcf3b1'
BASE_REV='8a4288a76071f7280aedbdb3253bdb9e9d5d84bb'
VAE_REV='31f26fdeee1355a5c34592e401dd41e45d25a493'
ATTN_REV='2969fcf85fe62f2036605716f0b56f0b81d01d79'


def download(cache):
    from huggingface_hub import snapshot_download
    cache.mkdir(parents=True,exist_ok=True)
    source=cache/'CatVTON'
    if not source.exists():
        subprocess.run(['git','init',str(source)],check=True)
        subprocess.run(['git','-C',str(source),'fetch','--depth','1','https://github.com/Zheng-Chong/CatVTON.git',SOURCE_REV],check=True)
        subprocess.run(['git','-C',str(source),'checkout','--detach','FETCH_HEAD'],check=True)
    actual=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
    if actual!=SOURCE_REV: raise RuntimeError('The cached CatVTON source has a different revision. Choose a new cache directory.')
    base=snapshot_download('stable-diffusion-v1-5/stable-diffusion-inpainting',revision=BASE_REV,
        allow_patterns=['scheduler/*','feature_extractor/*','tokenizer/*','text_encoder/config.json','text_encoder/model.fp16.safetensors','unet/config.json','unet/diffusion_pytorch_model.fp16.safetensors','safety_checker/config.json','safety_checker/model.fp16.safetensors'])
    local=cache/'inpainting-base'
    for src in Path(base).rglob('*'):
        if src.is_file():
            target=local/str(src.relative_to(base)).replace('.fp16.safetensors','.safetensors')
            target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists(): target.symlink_to(src.resolve())
    vae=snapshot_download('stabilityai/sd-vae-ft-mse',revision=VAE_REV,allow_patterns=['config.json','diffusion_pytorch_model.safetensors'])
    attn=snapshot_download('zhengchong/CatVTON',revision=ATTN_REV,allow_patterns=['mix-48k-1024/attention/model.safetensors'])
    (cache/'tryon-models.json').write_text(json.dumps({'base':str(local),'attention':attn,'vae':vae},indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env',type=Path,default=Path.home()/'venvs/ai-closet-tryon')
    parser.add_argument('--cache',type=Path,default=Path.home()/'.cache/ai-closet')
    parser.add_argument('--download-only',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.download_only:
        download(args.cache.resolve());return
    import torch
    if not torch.cuda.is_available(): raise RuntimeError('Run setup from the working CUDA/vLLM environment.')
    target=args.env.resolve()
    source_sites=[p for p in site.getsitepackages() if str(Path(sys.prefix)) in p]
    if not source_sites: raise RuntimeError('Activate the existing vLLM virtual environment first.')
    # Reuse torch/CUDA wheels read-only; override only image-library packages locally.
    if target.exists() and not list(target.glob('lib/python*/site-packages/closet_torch_runtime.pth')):
        raise RuntimeError('The destination already exists and is not a managed try-on environment.')
    if not target.exists(): subprocess.run([sys.executable,'-m','venv','--without-pip',str(target)],check=True)
    python=target/'bin/python'
    target_site=subprocess.check_output([str(python),'-c','import site;print(site.getsitepackages()[0])'],text=True).strip()
    (Path(target_site)/'closet_torch_runtime.pth').write_text('\n'.join(source_sites)+'\n')
    requirements=Path(__file__).resolve().parents[1]/'requirements-tryon.txt'
    subprocess.run([sys.executable,'-m','pip','--python',str(python),'install','--no-deps','-r',str(requirements)],check=True)
    subprocess.run([str(python),str(Path(__file__).resolve()),'--download-only','--cache',str(args.cache.resolve())],check=True)
    subprocess.run([str(python),'-c','import torch;from diffusers import AutoencoderKL;from transformers import CLIPImageProcessor;assert torch.cuda.is_available();print("Try-on runtime ready:",torch.cuda.get_device_name(0))'],check=True)
    print('Setup complete. Restart AI Closet and open Virtual try-on.')

if __name__=='__main__': main()
