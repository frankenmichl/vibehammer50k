"""How much context fits for an Ollama model on this machine's GPU.

    make context MODEL=qwen3.6:35b
    python context_size.py --model gemma4:26b --sizes 24576 32768 65536

1. Estimates the KV cache per token from the model's architecture
   (/api/show), including hybrid models where only some layers keep a
   cache (qwen3.6: every 4th layer; the rest are state-space layers).
2. Measures: loads the model with growing context sizes (a one-token
   request each) and reads /api/ps to see whether it still sits entirely on
   the GPU. The largest size that does is the suggestion for OLLAMA_NUM_CTX.

Loading models takes the GPU for a minute or two and pushes other models out
of it: don't run this while someone else uses that Ollama.
"""
import argparse
import json
import sys
import time

import httpx

from config import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL

DEFAULT_SIZES = [16384, 24576, 32768, 49152, 65536, 98304, 131072]


def kv_bytes_per_token(model_info: dict, bytes_per_value: int = 2) -> tuple[int | None, str]:
    """Estimated KV cache per token (f16 by default) and how it was worked out."""
    arch = model_info.get("general.architecture") or next(
        (k.split(".")[0] for k in model_info if k.endswith(".block_count")), "")
    get = lambda key: model_info.get(f"{arch}.{key}")  # noqa: E731
    layers, heads_kv = get("block_count"), get("attention.head_count_kv")
    heads, width = get("attention.head_count"), get("embedding_length")
    key_len = get("attention.key_length") or (width // heads if width and heads else None)
    value_len = get("attention.value_length") or key_len
    if isinstance(heads_kv, list):          # per-layer list in some architectures
        heads_kv = max(heads_kv)
    if not (layers and heads_kv and key_len):
        return None, f"architecture '{arch}': not enough information to estimate"
    interval = get("full_attention_interval")
    cached_layers = -(-layers // interval) if interval else layers
    per_token = cached_layers * heads_kv * (key_len + value_len) * bytes_per_value
    how = (f"{cached_layers} of {layers} layers with a KV cache" if interval else f"{layers} layers") + \
          f", {heads_kv} KV heads, {key_len}+{value_len} dims, {bytes_per_value} bytes"
    return per_token, how


def loaded(client: httpx.Client, url: str, model: str) -> dict | None:
    for m in client.get(f"{url}/api/ps").json().get("models", []):
        if m.get("name") == model or m.get("model") == model:
            return m
    return None


def measure(client: httpx.Client, url: str, model: str, num_ctx: int) -> dict:
    """Load the model with this context (a one-token request) and see where it sits."""
    started = time.time()
    client.post(f"{url}/api/generate", json={
        "model": model, "prompt": "ok", "stream": False, "keep_alive": "2m",
        "options": {"num_ctx": num_ctx, "num_predict": 1}}).raise_for_status()
    m = loaded(client, url, model) or {}
    size, vram = m.get("size") or 0, m.get("size_vram") or 0
    return {"num_ctx": num_ctx, "size_gb": round(size / 1e9, 1), "on_gpu_gb": round(vram / 1e9, 1),
            "all_on_gpu": bool(size) and vram >= size, "seconds": round(time.time() - started)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--model", default=DEFAULT_OLLAMA_MODEL)
    p.add_argument("--url", default=DEFAULT_OLLAMA_URL)
    p.add_argument("--sizes", nargs="*", type=int, default=DEFAULT_SIZES, help="context sizes to try, in tokens")
    p.add_argument("--estimate-only", action="store_true", help="don't load the model, only estimate")
    args = p.parse_args(argv)
    url = args.url.rstrip("/")
    with httpx.Client(timeout=600) as client:
        show = client.post(f"{url}/api/show", json={"model": args.model})
        if show.status_code != 200:
            print(f"Ollama doesn't know {args.model}: {show.text}", file=sys.stderr)
            return 1
        info = show.json()
        per_token, how = kv_bytes_per_token(info.get("model_info") or {})
        max_ctx = next((v for k, v in (info.get("model_info") or {}).items() if k.endswith(".context_length")), None)
        print(f"{args.model}: trained for up to {max_ctx or '?'} tokens of context")
        if per_token:
            print(f"KV cache ≈ {per_token / 1024:.0f} KB per token ({how}): "
                  + ", ".join(f"{n // 1024}k ≈ {per_token * n / 1e9:.1f} GB" for n in (24576, 65536, 131072)))
        else:
            print(f"KV cache: {how}")
        if args.estimate_only:
            return 0
        fits = None
        for num_ctx in sorted(args.sizes):
            if max_ctx and num_ctx > max_ctx:
                break
            r = measure(client, url, args.model, num_ctx)
            print(json.dumps(r))
            if not r["all_on_gpu"]:
                print(f"  {num_ctx} no longer fits on the GPU entirely ({r['on_gpu_gb']} of {r['size_gb']} GB)")
                break
            fits = num_ctx
        if fits:
            print(f"\nLargest context entirely on the GPU: {fits} tokens -> OLLAMA_NUM_CTX={fits}")
        else:
            print("\nEven the smallest size didn't fit on the GPU entirely.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
