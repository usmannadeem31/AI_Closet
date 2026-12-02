# Run AI Closet with Docker

This setup packages the website and its locally managed model server together so that the existing model switcher and GPU lock keep working. The website starts vLLM as a child process when you load a model. Only the website port is published; the model API stays inside the container. It is a single-process local prototype, not a multi-user production deployment.

## Choose a mode

| Mode | Hardware | What works |
| --- | --- | --- |
| `gpu` | Linux x86-64, compatible NVIDIA GPU and driver | Website, Qwen text/image analysis, weather, wardrobe search, retrieval and agents; generated pictures require the optional setup below |
| `ui` | Docker-supported machine, no GPU needed | Interface, profiles, saved wardrobe and imported library; no local AI inference or picture generation |
| `test` | No GPU needed | Mocked boundary and regression tests, using temporary data |

The native application was tested on Ubuntu, an RTX 4060 with 8 GB VRAM and 16 GB RAM. These are tested specifications, not a guarantee for every GPU. The FP8 models require compatible hardware and vLLM support. This CUDA setup does not support local inference on a MacBook's Apple GPU. A MacBook can access a running GPU host through the existing private remote-access setup.

## Prerequisites

1. Install [Docker Engine](https://docs.docker.com/engine/install/) and the [Compose plugin](https://docs.docker.com/compose/install/).
2. For GPU mode, install a compatible NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), including its Docker runtime configuration.
3. Confirm `nvidia-smi`, `docker version`, and `docker compose version` work on the host. GPU reservations follow [Docker's GPU configuration](https://docs.docker.com/compose/how-tos/gpu-support/).
4. Allow room for a large PyTorch/CUDA image, model downloads and optional datasets. The image and caches may consume many gigabytes. Internet access is required initially; weather and shopping tools need it when used.

The image installs the pinned vLLM version from `requirements.txt`, which resolves its CUDA/PyTorch packages. The host driver must support that runtime. The native environment currently uses PyTorch `2.13.0+cu132` with NVIDIA driver `595.91.07`; this is an observed configuration, not a stated minimum driver version.

## Start with a GPU

```bash
git clone https://github.com/usmannadeem31/AI_Closet.git
cd AI_Closet
docker compose --profile gpu config --quiet
docker compose --profile gpu up --build -d closet
```

Open http://127.0.0.1:7860. Select **Qwen 2B · FP8**, click **Load selected model**, and wait. The first load downloads model weights. Then analyze the included sample shirt or ask a question. To try the two-agent path, enable **Personalized outfit advice** in Ask AI. A new wardrobe is empty, so add clothes or import library examples before expecting a complete saved outfit.

Check GPU access and logs:

```bash
docker compose exec closet python -c "import torch; print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'GPU unavailable')"
docker compose logs -f closet
docker compose exec closet tail -n 60 /app/logs/gui-model-2b.log
```

The health check confirms the website responds, not that the model is loaded. Check model readiness in the sidebar. If the GPU is unavailable, fix the host driver/toolkit setup before trying to load the model. If it runs out of memory, close other GPU jobs and start with 2B.

Stop the containers without deleting saved data:

```bash
docker compose --profile gpu down
```

Do not add `--volumes`/`-v` unless you intend to delete the persisted wardrobes and caches. Stop any native AI Closet server first if port 7860 is occupied, or copy `.env.example` to `.env` and change `AI_CLOSET_PORT` (for example, 7861). The port mapping stays on `127.0.0.1`; it does not expose the household app publicly.

## Interface-only mode

```bash
docker compose --profile ui up --build -d ui
```

Open the same address. Run only one of `ui` and `closet` at a time: they use the same port and data volumes. The UI image deliberately excludes vLLM; model loading reports that GPU setup is required. Stop it with `docker compose --profile ui down` before switching to GPU mode.

## Run tests

```bash
docker compose --profile test run --build --rm tests
```

The test container has no network, GPU or user-data mounts. It runs the website and agent unit tests with mocked model/provider responses. These checks do not establish model accuracy.

## Optional dataset

The repository does not include the large fashion database. Download the dataset described in [README.md](README.md#import-the-dataset), then:

```bash
docker compose cp /path/to/fashion-product-images-small.zip closet:/tmp/fashion.zip
docker compose exec closet python scripts/import_fashion.py /tmp/fashion.zip
```

This creates `/app/data/fashion.sqlite3`. The importer replaces an existing clothing-library database, but leaves personal wardrobes untouched. For UI mode, replace `closet` with `ui` in both commands. Use **Add to My wardrobe** or **Add 30 men's starter clothes** afterward; these are labeled dataset examples, not AI predictions or real possessions.

## Optional generated outfit pictures

Image generation uses older Transformers/Diffusers versions in an isolated environment. Do not install `requirements-tryon.txt` directly into the vLLM environment.

In GPU mode, stop the AI using the sidebar before setup, then run:

```bash
docker compose exec closet python scripts/setup_tryon.py
docker compose restart closet
```

This reuses the container's CUDA PyTorch packages, installs the isolated image dependencies and downloads pinned image-model assets. The image environment and caches persist in named volumes. If you rebuild with a different Python/runtime version, recreate the optional image environment using a fresh environment directory rather than reusing incompatible installed packages. See [TRYON_README.md](TRYON_README.md) for model licenses, credits and visual limitations.

## Data, secrets and access

| Volume | Contents |
| --- | --- |
| `closet-data` | Main wardrobe, profiles/account settings, library, demo selection, sample and generated previews |
| `closet-logs` | Runtime/tool logs and private agent traces |
| `closet-cache` | Hugging Face and image-model caches |
| `closet-image-env` | Optional isolated image environment |

Docker prefixes these volumes with the Compose project name. A fresh volume starts empty except for the bundled sample; your host project's databases are not copied into the image. Back up while the app is idle (no saves or AI jobs), using `docker compose cp closet:/app/data ./closet-data-backup`, then keep that backup private.

Optional `HF_TOKEN` and `SERPAPI_API_KEY` are passed at runtime from the host environment or an untracked `.env` file. No OpenAI API key is needed. Without SerpApi, shopping supplies search links rather than verified product cards. Do not put secrets in Docker build arguments. `.dockerignore` excludes local databases, `.env` files, caches, logs and model weights, and the Dockerfile copies only runtime source and the sample image.

The image runs as a non-root user. Profiles still share household access; Docker does not add authentication. For a MacBook at another location, configure Tailscale on the Docker host as described in the main README; its Serve proxy targets the published loopback website port. Configure the exact allowed Tailscale hostname inside the container's `data/remote-host.txt` before restarting the container. No Tailscale credentials are baked into the image.

## Compatibility and verification

Verified on Ubuntu with an RTX 4060 (8 GB): the GPU image builds, all 63 regression tests pass in the separate test container, and Qwen 2B FP8 completes both text and sample-image requests inside the GPU container. A reviewed clothing entry survives a container restart through the named data volume. The tested container resolved PyTorch 2.13.0+cu130. The GPU image includes a C/C++ compiler because Triton compiles a helper at model startup.

These are smoke tests, not a load benchmark or a hardware compatibility guarantee. The 4B model and optional image-generation setup have not been verified inside Docker. Direct dependencies are pinned; transitive packages and the base image tag are not a complete immutable lock.
