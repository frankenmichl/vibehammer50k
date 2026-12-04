"""How much context fits for an Ollama model on this machine's GPU.

    make context MODEL=qwen3.6:35b
    python context_size.py --model gemma4:26b --sizes 24576 32768 65536

1. Estimates the KV cache per token from the model's architecture
   (/api/show), including hybrid models where only some layers keep a
   cache (qwen3.6: every 4th layer; the rest are state-space layers).
2. Measures: fills the context for real (a long prompt, one token of
   answer) at growing sizes and compares how fast the model reads it with a
   short prompt. Reading slows down with length anyway (to about half at
   60k tokens); if part of the model or its cache spills over to the CPU, it
   collapses to a fraction. The largest size that reads at more than a
   quarter of the short prompt's speed is the suggestion for OLLAMA_NUM_CTX.
   (Ollama's memory figures in /api/ps can't tell: current models reserve
   their cache as it fills, and some report far less than they use.)

This takes several minutes (a 60k-token prompt alone needs 2-4) and keeps the
GPU busy: don't run it while someone else uses that Ollama.
"""
import argparse
import json
import sys
import time

import httpx

from config import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL

DEFAULT_SIZES = [24576, 32768, 49152, 65536]
FILLER = "The Necron Warriors advance across the dead world, gauss flayers raised. "   # ~15 tokens
SPILL_FACTOR = 0.25     # reading slower than this share of the short prompt's speed: spilled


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


def read_speed(client: httpx.Client, url: str, model: str, num_ctx: int, tokens: int) -> dict:
    """Send a prompt of about `tokens` tokens with this context; how fast is it read?"""
    started = time.time()
    r = client.post(f"{url}/api/generate", json={
        "model": model, "prompt": FILLER * max(1, tokens // 15), "stream": False, "keep_alive": "2m",
        "options": {"num_ctx": num_ctx, "num_predict": 1}})
    r.raise_for_status()
    d = r.json()
    n, seconds = d.get("prompt_eval_count") or 0, (d.get("prompt_eval_duration") or 1) / 1e9
    return {"num_ctx": num_ctx, "prompt_tokens": n, "tokens_per_second": round(n / seconds),
            "seconds": round(time.time() - started)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--model", default=DEFAULT_OLLAMA_MODEL)
    p.add_argument("--url", default=DEFAULT_OLLAMA_URL)
    p.add_argument("--sizes", nargs="*", type=int, default=DEFAULT_SIZES, help="context sizes to try, in tokens")
    p.add_argument("--estimate-only", action="store_true", help="don't load the model, only estimate")
    p.add_argument("--no-save", action="store_true",
                   help="only print the result (by default the app stores it and uses it for this model)")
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
        base = read_speed(client, url, args.model, 8192, 4000)
        print(f"short prompt: {json.dumps(base)}")
        fits = None
        for num_ctx in sorted(args.sizes):
            if max_ctx and num_ctx > max_ctx:
                break
            r = read_speed(client, url, args.model, num_ctx, int(num_ctx * 0.9))
            ratio = r["tokens_per_second"] / max(1, base["tokens_per_second"])
            print(f"{json.dumps(r)}  ({ratio:.0%} of the short prompt's speed)")
            if ratio < SPILL_FACTOR:
                print(f"  {num_ctx}: reading collapsed, the model or its cache no longer fits on the GPU")
                break
            fits = num_ctx
            print(f"  a prompt this long takes about {r['seconds']} s just to read")
        if fits:
            print(f"\nLargest context that still fits: {fits} tokens.\n"
                  "Long prompts take time to read, so a bigger window only pays where the prompt needs it.")
            if not args.no_save:
                from inventory import save_model_context
                save_model_context(args.model, fits)
                print(f"Stored: the app now uses {fits} tokens of context for {args.model} (no restart needed).")
        else:
            print("\nEven the smallest size made reading collapse: try a smaller model.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
