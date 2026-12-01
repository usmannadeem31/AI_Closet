# Virtual try-on

AI Closet can preview a shirt on one fixed male reference model using CatVTON.
The original reference is used for every request. A fixed upper-body mask and
image compositing preserve the face and pixels outside the shirt area.
This is an experimental visual preview, not a fit/size prediction.

## Run on the existing Ubuntu installation

```bash
cd ~/projects/AI_Closet
source ~/venvs/vllm/bin/activate
python scripts/setup_tryon.py   # first installation only
bash start_gui.sh
```

Open http://127.0.0.1:7860 and choose **Virtual try-on**. Use **Try the demo jersey** for a clear first example. Select a saved shirt,
upload a shirt image, or click **Preview on model** on a men's shirt in the
clothing library. Click **Generate preview**. A repeat of the same image uses
the saved result. Refreshing the browser preserves job progress and the latest result.

Use front-facing, short-sleeved shirts/polos/T-shirts on a plain background for
best results. Tiny library images are accepted but produce a quality notice; testing found that small on-person thumbnails can produce distorted garments. Use clear garment-only photos for a useful preview.
Long sleeves, jackets, pants, shoes and whole outfits are not validated in this version.

## Hardware and isolation

- Tested target: NVIDIA RTX 4060 with 8 GB VRAM, Ubuntu, Python 3.12.
- CatVTON: 384 × 512 output, BF16 computation, 30 steps, guidance 2.5, seed 42.
- One GPU job at a time. The website stops only a Qwen process it owns before
  image generation. It refuses to stop a model launched from another terminal.
- Load Qwen again after preview generation to resume chat or photo cataloging.
- Image inference runs in a child process that exits after each job and frees
  GPU memory. Startup adds latency. Jobs time out after 10 minutes.
- Setup creates `~/venvs/ai-closet-tryon`, with image-library versions isolated
  from vLLM. It shares the existing vLLM torch/CUDA packages read-only, so keep
  that environment installed. The main environment is not upgraded/downgraded.
- Setup downloads pinned code and several GB of weights. Once installed, generation
  runs offline. No uploaded clothing image is sent to an external API.

Environment overrides: `AI_CLOSET_TRYON_PYTHON` and `AI_CLOSET_TRYON_CACHE`.
Set them when launching the website if you supplied custom `--env` or `--cache`
paths to setup.

## Files and diagnostics

- `web/tryon.py`: validation, source selection, background jobs, result cache, API.
- `web/tryon_ui.js`: selection, generation progress and preview display.
- `web/assets/tryon/`: fixed person image and upper-body editing mask.
- `scripts/tryon_worker.py`: isolated CatVTON inference and compositing.
- `data/tryon/<job-id>/`: input garment, job metadata, metrics, output and worker log.
  These local outputs are git-ignored. No personal wardrobe records are modified.
- `~/.cache/ai-closet/`: upstream code and model configuration; weights use the
  Hugging Face cache.

For failure details, inspect `data/tryon/<job-id>/worker.log`. A failed job returns
a visible error and can be retried. Interrupted jobs are marked failed at restart.
Closing the website cancels only its own image worker.

Run the app and try-on tests without GPU generation:

```bash
python -m unittest discover -s web -p 'test_*.py' -v
```

## Credits and model terms

CatVTON: https://github.com/Zheng-Chong/CatVTON
Pinned source: `7818397f25613beedb3d861a34769f607cfcf3b1`.
Weights: `zhengchong/CatVTON`, mix-48k-1024; the project and weights use
CC BY-NC-SA 4.0 (research/non-commercial use).
Base: `stable-diffusion-v1-5/stable-diffusion-inpainting`; VAE:
`stabilityai/sd-vae-ft-mse`. Their model cards contain their respective terms.
The original CatVTON safety checker remains enabled.

The fixed reference photo is CatVTON's
`resource/demo/example/person/men/model_5.png`, which its demo credits to
OOTDiffusion / OutfitAnyone examples. It is a reference sample, not the user's
photo or a claim that the person actually wore generated garments.
The polygon mask is specific to this reference; replacing only the person photo
without redoing the mask is unsupported. Clothing detail, text and logos can change.


## Outfit pictures inside Ask AI

Ask AI now has **Include an outfit picture**, enabled by default. Describe an occasion
or specific outfit and press Ask AI once. Qwen 2B or 4B produces a validated JSON
plan (top, bottom, shoes) and an explanation. The same plan is shown as text and
passed automatically to a local Stable Diffusion 1.5 inpainting worker. Ordinary
questions can return a null outfit and do not generate an image. Uncheck the option
for the original text-only behavior.

The picture appears below the answer. It is an approximate outfit illustration,
not a photograph of owned garments or a guarantee of exact brands, fit or color.
A fixed reference face is preserved; the body, pose and clothing are synthesized.
The reference photo is resized into a full-body canvas, and the body and background outside
a fixed head/neck region are regenerated. This differs from the separate CatVTON shirt try-on page,
which takes an actual garment image. Reference attribution is in
web/assets/tryon/ATTRIBUTION.md.

On an 8 GB GPU, the website stops its own Qwen process before rendering the picture.
The next Ask AI request automatically loads the selected Qwen model again. This
adds model-loading time. An externally started vLLM process is never stopped;
in that case the text is retained and a visible message explains why the image
could not start. Image failure also retains the text. Answers and job IDs survive
refresh in this browser tab's session storage; images and metrics are saved under
data/tryon (ignored by Git).

Run the existing setup command again after updating: the image worker additionally
needs the pinned base model's tokenizer and text encoder. No new CUDA environment
is required. The text encoder is FP16; Qwen remains FP8. These are separate models.
See https://huggingface.co/docs/diffusers/api/pipelines/stable_diffusion/inpaint
for the text-guided inpainting pipeline. Worker prompts are length-checked instead
of silently truncated. Output safety checking stays enabled.

Weather-aware prompts can first call `get_weather` and then generate the outfit
picture from the weather-informed recommendation. See WEATHER_README.md.
