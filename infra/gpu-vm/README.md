# GPU host runbook (Vultr A40 48 GB, region `lax`)

How to run this sample and its model gates on one rented CUDA machine. It was
written for a Vultr Cloud GPU instance with an NVIDIA A40 (48 GB) in `lax` on
Ubuntu 22.04 or 24.04; any Linux host with one NVIDIA GPU works the same way. The
reference run uses the official bf16 weights (`FLUX_QUANT=bf16`), which need about
34 GB and fit an A40 without CPU offload. Provisioning a paid instance is a
human-approved action.

The API and the web app both run on the GPU host. Nothing listens publicly: you
reach the UI through an SSH tunnel, because the API is unauthenticated and
bucket-wide, and anyone who reaches it can erase a user (see
[docs/SECURITY.md](../../docs/SECURITY.md)).

## 1. Check the driver

```bash
nvidia-smi
```

You should see the GPU, its memory (about 46 GB usable on an A40) and a CUDA
version of 12.x or newer. If `nvidia-smi` is missing, use the provider's GPU image
(Vultr ships one with the driver preinstalled) rather than installing a driver by
hand.

## 2. Install the toolchain

```bash
sudo apt-get update && sudo apt-get install -y git curl build-essential
curl -LsSf https://astral.sh/uv/install.sh | sh        # uv, for Python 3.12
curl -fsSL https://fnm.vercel.app/install | bash         # Node version manager
source ~/.bashrc
fnm install 22 && corepack enable                        # Node 22 + pnpm
uv python install 3.12
```

## 3. Clone, set up, configure

```bash
git clone https://github.com/backblaze-b2-samples/flux-generated-image-storage.git
cd flux-generated-image-storage
pnpm run setup
```

`pnpm run setup` creates `services/api/.venv` with Python 3.12 and installs the
locked API dependencies. Then fill in the repo-root `.env` (created from
`.env.example`) with your B2 key, bucket and region, your `HF_TOKEN` (from the
account that accepted the FLUX.1 [schnell] terms on its model page), and add:

```bash
FLUX_QUANT=bf16
HF_HOME=/mnt/local/hf-cache       # fast local disk, not a network volume
```

Put `HF_HOME` on the instance's local NVMe: the pinned weights are about 34 GB and
load at every API start. Leave `HF_ENDPOINT` unset (or `https://huggingface.co`).
Use a dedicated bucket and a key scoped to it, and keep the bucket's default of
keeping all versions.

## 4. Install the model stack

```bash
services/api/.venv/bin/pip install -r services/api/requirements-model.txt
services/api/.venv/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

The second line must print `True`. On Linux x86_64 the default PyTorch wheel is the
CUDA build.

## 5. Run the preflight

```bash
pnpm gpu:preflight
```

It loads the resolved configuration (the first run downloads the weights into
`HF_HOME`), generates 2 images at 512x512 in 4 steps and prints one JSON object:
device, GPU name, quantization, peak memory, seconds per image and images per
minute. It writes nothing to B2 and exits non-zero if generation fails or, with
bf16 and no offload, peak memory exceeds 46 GiB.

## 6. Run the self-test and the validation run

```bash
RUN_LIVE_GPU_TESTS=1 pnpm test:live:gpu
```

The self-test generates for two throwaway users, ages with a future `as_of`,
checks every link and checksum, erases one user, proves zero versions remain and
cleans up after itself. Then run the CLI validation at the reference size:

```bash
cd services/api
printf 'A ceramic teapot on a wooden table, product photo\nA red bicycle against a brick wall\nA glass of water on a windowsill at dusk\n' > prompts.txt
.venv/bin/python scripts/flux_store.py generate --users val-a,val-b,val-c --prompts-file prompts.txt --per-user 4 --resolution 1024
.venv/bin/python scripts/flux_store.py age --as-of 2099-01-01T00:00:00+00:00            # dry run: every output listed
.venv/bin/python scripts/flux_store.py age --as-of 2099-01-01T00:00:00+00:00 --apply
.venv/bin/python scripts/flux_store.py erase val-a --apply
.venv/bin/python scripts/flux_store.py report
```

Fill the README "Tested configuration" row from the preflight JSON, the
`generate` and `report` output (images per minute, bytes stored per user), the
age result and the erase result (`remaining_versions: 0`). Figures for any post
come only from this run.

## 7. Open the UI through a tunnel

On the GPU host:

```bash
pnpm dev
```

On your laptop:

```bash
ssh -N -L 3000:localhost:3000 -L 8000:localhost:8000 <user>@<gpu-host>
```

Open `http://localhost:3000`. The browser talks to the API on `localhost:8000`
through the same tunnel, so the default CORS settings work. Do not open ports 3000
or 8000 in the provider firewall.

Do not run the CLI against users the running API is writing: the API process is
meant to be the single writer of each manifest (see
[docs/RELIABILITY.md](../../docs/RELIABILITY.md)).

## 8. Teardown

- Stop `pnpm dev` and close the tunnel.
- Erase the validation users (`flux_store.py erase val-b --apply`, `val-c`) so their
  outputs and every version are gone; delete their audit records only under
  `flux/audit/erase/` and only if you do not need them as evidence.
- Destroy the instance when the attended run is over: GPU instances bill by the
  hour whether or not a job is running.
