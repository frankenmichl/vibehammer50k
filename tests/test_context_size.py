"""Estimating the KV cache per token from an Ollama model's architecture."""
from context_size import kv_bytes_per_token


def test_classic_architecture():
    info = {"general.architecture": "qwen3moe", "qwen3moe.block_count": 48, "qwen3moe.attention.head_count": 32,
            "qwen3moe.attention.head_count_kv": 4, "qwen3moe.attention.key_length": 128,
            "qwen3moe.attention.value_length": 128}
    per_token, how = kv_bytes_per_token(info)
    assert per_token == 48 * 4 * (128 + 128) * 2          # 96 KB, as measured: 2.3 GB at 24k
    assert "48 layers" in how


def test_hybrid_architecture_only_counts_attention_layers():
    """qwen3.6: every 4th of 41 layers has a KV cache, the rest are state-space layers."""
    info = {"general.architecture": "qwen35moe", "qwen35moe.block_count": 41, "qwen35moe.attention.head_count": 16,
            "qwen35moe.attention.head_count_kv": 2, "qwen35moe.attention.key_length": 256,
            "qwen35moe.attention.value_length": 256, "qwen35moe.full_attention_interval": 4}
    per_token, how = kv_bytes_per_token(info)
    assert per_token == 11 * 2 * 512 * 2 and "11 of 41 layers" in how


def test_unknown_architecture():
    assert kv_bytes_per_token({"general.architecture": "mystery"})[0] is None
