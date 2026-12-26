"""Run only inside the assigned Colab VM. Model names match the tested films."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CLIP = "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
VAE = "vae/wan_2.1_vae.safetensors"
S2V = "diffusion_models/wan2.2_s2v_14B_fp8_scaled.safetensors"
AUDIO_ENCODER = "audio_encoders/wav2vec2_large_english_fp16.safetensors"
S2V_LORA = "loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"
I2V = {side: f"diffusion_models/wan2.2_i2v_{side}_noise_14B_fp8_scaled.safetensors" for side in ("high", "low")}
I2V_LORA = {side: f"loras/wan2.2_i2v_lightx2v_4steps_lora_v1_{side}_noise.safetensors" for side in I2V}
COMFY_REPO = "https://github.com/Comfy-Org/ComfyUI.git"
TTS_MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
COMFY_API = "http://127.0.0.1:8197/api/"


def command(*args, cwd=None):
    subprocess.run([str(s) for s in args], cwd=cwd, check=True)


def prep_video(root, mode):
    os.environ.setdefault("HF_XET_NUM_CONCURRENT_RANGE_GETS", "8")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "140")
    from huggingface_hub import hf_hub_download

    comfy = root / "ComfyUI"
    command("git", "clone", "-q", "--depth", "1", COMFY_REPO, comfy)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=comfy, text=True).strip()
    print(f"COMFY_REVISION {revision}", flush=True)
    requirements = comfy / "video-requirements.txt"
    requirements.write_text("".join(
        line for line in (comfy / "requirements.txt").read_text().splitlines(keepends=True)
        if line.split("=")[0].strip() not in {"torch", "torchvision", "torchaudio"}
    ))
    main_model_repo = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
    assets = [("Comfy-Org/Wan_2.1_ComfyUI_repackaged", name) for name in (CLIP, VAE)]
    models = [S2V, AUDIO_ENCODER, S2V_LORA] if mode == "s2v" else [*I2V.values(), *I2V_LORA.values()]
    assets += [(main_model_repo, name) for name in models]

    def download(item):
        repo, name = item
        cached = Path(hf_hub_download(repo, "split_files/" + name))
        output = comfy / "models" / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.symlink_to(cached)
        print(f"MODEL {name} {cached.parent.name}", flush=True)

    with ThreadPoolExecutor(max_workers=len(assets) + 1) as pool:
        pip = pool.submit(command, sys.executable, "-m", "pip", "install", "-q", "-r", requirements, "torchsde")
        for _ in pool.map(download, assets):
            pass
        pip.result()
    log = root / "comfy.log"
    with log.open("w") as log_stream:
        process = subprocess.Popen(
            [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8197", "--disable-auto-launch",
             "--use-pytorch-cross-attention", "--disable-pinned-memory", "--disable-smart-memory",
             "--preview-method", "none"], cwd=comfy, stdout=log_stream, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True,
        )
    for _ in range(120):
        if process.poll() is not None:
            break
        try:
            api("system_stats")
            print("SETUP_OK")
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError("ComfyUI failed to start\n" + log.read_text()[-2400:])


def api(route, payload=None):
    request = urllib.request.Request(
        COMFY_API + route, data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(exc.read().decode(errors="replace")[-3000:]) from exc


def graph_for(shot, supported=None):
    graph = {}

    def add(key, node_type, **inputs):
        graph[key] = {"class_type": node_type, "inputs": inputs}
        return [key, 0]

    name = shot["name"]
    reference = add("reference", "LoadImage", image=f"{name}_in.png")
    clip = add("encoder", "CLIPLoader", clip_name=Path(CLIP).name, type="wan")
    positive = add("positive", "CLIPTextEncode", text=shot["prompt"], clip=clip)
    negative = add("negative", "CLIPTextEncode", text=shot["negative"], clip=clip)
    vae = add("vae", "VAELoader", vae_name=Path(VAE).name)
    condition = dict(positive=positive, negative=negative, vae=vae, width=shot["width"],
                     height=shot["height"], length=shot["frames"], batch_size=1)
    sampler = dict(positive=["condition", 0], negative=["condition", 1], latent_image=["condition", 2],
                   cfg=1.0, scheduler="simple")

    if shot["mode"] == "i2v":
        if shot.get("end_image"):
            last = add("end_image", "LoadImage", image=f"{name}_end.png")
            add("condition", "WanFirstLastFrameToVideo", start_image=reference, end_image=last, **condition)
        else:
            add("condition", "WanImageToVideo", start_image=reference, **condition)
        for index, side in enumerate(I2V):
            base = add(side + "_model", "UNETLoader", unet_name=Path(I2V[side]).name, weight_dtype="default")
            lora = add(side + "_lora", "LoraLoaderModelOnly", model=base,
                       lora_name=Path(I2V_LORA[side]).name, strength_model=1.0)
            model = add(side + "_shift", "ModelSamplingSD3", model=lora, shift=5.0)
            latent = add(
                side + "_sample", "KSamplerAdvanced", model=model, add_noise="disable" if index else "enable",
                noise_seed=shot["seed"], steps=4, sampler_name="euler", start_at_step=index * 2,
                end_at_step=(index + 1) * 2, return_with_leftover_noise="disable" if index else "enable", **sampler,
            )
            sampler["latent_image"] = latent
        first_frame = 0
    else:
        audio = add("audio", "LoadAudio", audio=f"{name}_drive.wav")
        field = "audio_encoder_name"
        if supported:
            required = supported("AudioEncoderLoader")
            if field not in required and len(required) == 1:
                field = next(iter(required))
        encoder = add("audio_encoder", "AudioEncoderLoader", **{field: Path(AUDIO_ENCODER).name})
        encoded = add("encoded", "AudioEncoderEncode", audio_encoder=encoder, audio=audio)
        add("condition", "WanSoundImageToVideo", ref_image=reference, audio_encoder_output=encoded, **condition)
        base = add("s2v_model", "UNETLoader", unet_name=Path(S2V).name, weight_dtype="default")
        lora = add("s2v_lora", "LoraLoaderModelOnly", model=base,
                   lora_name=Path(S2V_LORA).name, strength_model=1.0)
        model = add("s2v_shift", "ModelSamplingSD3", model=lora, shift=8.0)
        sampled = add("s2v_sample", "KSampler", model=model, seed=shot["seed"], steps=shot["steps"],
                      sampler_name="uni_pc", denoise=1.0, **sampler)
        prefix = add("prefix", "LatentCut", samples=sampled, dim="t", index=0, amount=1)
        latent = add("combined", "LatentConcat", samples1=prefix, samples2=sampled, dim="t")
        first_frame = 3

    if first_frame or shot["frames"] >= 61:
        frames = add("decoded", "VAEDecodeTiled", samples=latent, vae=vae,
                     tile_size=576 if first_frame else 640, overlap=80 if first_frame else 96,
                     temporal_size=48, temporal_overlap=8)
    else:
        frames = add("decoded", "VAEDecode", samples=latent, vae=vae)
    if first_frame:
        frames = add("trimmed", "ImageFromBatch", image=frames, batch_index=first_frame, length=shot["frames"])
    add("save", "SaveImage", images=frames, filename_prefix=f"{name}/take")
    return graph


def shoot(root, folder, shot):
    from PIL import Image, ImageOps

    comfy = root / "ComfyUI"
    input_dir = comfy / "input"
    input_dir.mkdir(exist_ok=True)
    name = shot["name"]
    size = (shot["width"], shot["height"])
    for filename, suffix in ((shot["image"], "in"), (shot.get("end_image"), "end")):
        if filename:
            with Image.open(folder / filename) as source:
                ImageOps.fit(source.convert("RGB"), size, Image.Resampling.LANCZOS,
                             centering=(shot["center"], .5)).save(input_dir / f"{name}_{suffix}.png")
    if shot["mode"] == "s2v":
        shutil.copyfile(folder / shot["audio"], input_dir / f"{name}_drive.wav")
    graph = graph_for(shot, lambda typ: api("object_info/" + typ)[typ]["input"]["required"])
    (folder / "workflow.json").write_text(json.dumps(graph, ensure_ascii=False, indent=2))
    prompt_id = api("prompt", {"prompt": graph})["prompt_id"]
    while True:
        entry = api("history/" + prompt_id).get(prompt_id)
        if entry:
            break
        time.sleep(3)
    images = entry.get("outputs", {}).get("save", {}).get("images", [])
    if len(images) != shot["frames"]:
        raise RuntimeError(f"Expected {shot['frames']} frames, received {len(images)}\n" +
                           (root / "comfy.log").read_text()[-2600:])
    raw = folder / "result.mp4"
    ffmpeg = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "image2pipe", "-vcodec", "png",
              "-r", "16", "-i", "-", "-c:v", "libx264", "-crf", "11", "-preset", "veryfast",
              "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(raw)]
    with subprocess.Popen(ffmpeg, stdin=subprocess.PIPE) as encoder:
        for image in images:
            encoder.stdin.write((comfy / "output" / image["subfolder"] / image["filename"]).read_bytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg failed in Colab")
    shutil.rmtree(comfy / "output" / name)
    result_receipt(raw)


def prep_voice(root):
    packages = root / "speechpk"
    command(sys.executable, "-m", "pip", "install", "--target", packages, "-q", "--no-deps",
            "qwen-tts", "transformers==4.57.3", "tokenizers==0.22.2", "huggingface_hub==0.36.2",
            "sox", "onnxruntime", "einops", "soundfile", "librosa", "safetensors", "accelerate", "soxr")
    if not shutil.which("sox"):
        command("apt-get", "install", "-qq", "-y", "sox")
    print("SETUP_OK")


def talk(root, folder, take):
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "180")
    sys.path.insert(0, str(root / "speechpk"))
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    torch.manual_seed(take["seed"])
    model = Qwen3TTSModel.from_pretrained(
        TTS_MODEL, device_map="cuda:0",
        dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16,
        attn_implementation="sdpa",
    )
    wavs, rate = model.generate_custom_voice(
        text=take["text"], speaker=take["speaker"], language=take["language"], instruct=take["direction"],
        temperature=take["temperature"], max_new_tokens=take["max_new_tokens"],
    )
    output = folder / "result.wav"
    sf.write(output, wavs[0], rate, subtype="PCM_16")
    result_receipt(output)


def result_receipt(path):
    with path.open("rb") as handle:
        print("RESULT_SHA256", hashlib.file_digest(handle, "sha256").hexdigest(), flush=True)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=["setup", "render"])
    cli.add_argument("root", type=Path)
    cli.add_argument("mode", choices=["i2v", "s2v", "tts"])
    cli.add_argument("job", nargs="?", type=Path)
    args = cli.parse_args()
    if args.action == "setup":
        prep_voice(args.root) if args.mode == "tts" else prep_video(args.root, args.mode)
    else:
        spec = json.loads((args.job / "job.json").read_text())
        talk(args.root, args.job, spec) if args.mode == "tts" else shoot(args.root, args.job, spec)


if __name__ == "__main__":
    main()
