"""opus-mt models for CTranslate2, without PyTorch.

The Helsinki-NLP models on the Hugging Face hub are published for PyTorch and TensorFlow. Their
TensorFlow weights (``tf_model.h5``) are read with h5py and written as a CTranslate2 model in half
precision: about 150 MB per model instead of 300 MB, translating the same and faster on a CPU.

A model is downloaded and converted once, into ``~/.cache/finnreader/models/<model>/`` (or the
``models`` folder bundled with the standalone builds), then it works offline.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

BUNDLED = Path(__file__).with_name("models")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "finnreader" / "models"
HUB = "https://huggingface.co/{name}/resolve/main/{file}"
FILES = ("config.json", "vocab.json", "source.spm", "target.spm", "tf_model.h5")


def find(name: str) -> Path | None:
    """Return the converted model of a name if it is on this computer.

    Parameters
    ----------
    name : str
        Hub model name, e.g. ``"Helsinki-NLP/opus-mt-fi-en"``, or a folder holding a converted model.

    Returns
    -------
    Path or None
        The model's folder: the given one, the bundled one, then the downloaded one.
    """
    short = name.rstrip("/\\").split("/")[-1]
    return next((p for p in (Path(name), BUNDLED / short, CACHE / short) if (p / "model.bin").exists()), None)


def download(name: str, models: Path = CACHE) -> Path:
    """Download a model from the Hugging Face hub and convert it.

    Parameters
    ----------
    name : str
        Hub model name, e.g. ``"Helsinki-NLP/opus-mt-fi-en"``.
    models : Path
        Folder of the converted models.

    Returns
    -------
    Path
        The converted model's folder.

    Raises
    ------
    OSError
        If a file cannot be downloaded (no network, or the model has no TensorFlow weights).
    ValueError
        If the name is not a hub model name, or the model is not a Marian model this converter knows.
    """
    if not re.fullmatch(r"[\w-]+/\w[\w.-]*", name):  # the name can be typed in Settings: `out` below is replaced
        raise ValueError(f"not a model name of the hub: {name!r}")
    out = models / name.split("/")[-1]
    models.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=models) as tmp:  # the same disk: `out` is never a partly written model
        for file in FILES:
            with urllib.request.urlopen(HUB.format(name=name, file=file), timeout=60) as r, \
                    open(Path(tmp) / file, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        convert(Path(tmp), Path(tmp) / "model")
        shutil.rmtree(out, ignore_errors=True)
        os.replace(Path(tmp) / "model", out)
    return out


def convert(src: Path, out: Path) -> None:
    """Write a CTranslate2 model (half precision) from a Hugging Face Marian model's TensorFlow weights.

    This is what CTranslate2's own converter does for Marian, without loading the model in PyTorch.

    Parameters
    ----------
    src : Path
        Folder with ``config.json``, ``vocab.json``, ``source.spm``, ``target.spm`` and ``tf_model.h5``.
    out : Path
        Folder to write; it must not exist.
    """
    import h5py
    from ctranslate2.converters.converter import Converter
    from ctranslate2.converters.utils import fuse_linear
    from ctranslate2.specs import common_spec, transformer_spec

    config = json.loads((src / "config.json").read_text(encoding="utf-8"))
    if config.get("model_type") != "marian" or not config.get("share_encoder_decoder_embeddings", True):
        raise ValueError("only Marian models with one vocabulary are supported")
    weights: dict[str, np.ndarray] = {}
    with h5py.File(src / "tf_model.h5", "r") as h5:  # e.g. model/tf_marian_mt_model_1/model/encoder/layers.0/fc1/kernel:0
        def keep(path: str, item: Any) -> None:
            if not isinstance(item, h5py.Dataset):
                return
            path = path.removesuffix(":0")
            part = re.search(r"model/((?:encoder|decoder)/.+)", path)
            key = ("shared" if path.endswith("shared/weight") else "final_logits_bias" if path.endswith("final_logits_bias")
                   else part[1] if part else path)
            weights[key] = item[()].astype(np.float32)
        h5.visititems(keep)

    def linear(spec: Any, prefix: str) -> Any:
        spec.weight = weights[f"{prefix}/kernel"].T.copy()  # TensorFlow stores (in, out)
        spec.bias = weights[f"{prefix}/bias"]
        return spec

    def norm(spec: Any, prefix: str) -> None:
        spec.gamma, spec.beta = weights[f"{prefix}/gamma"], weights[f"{prefix}/beta"]

    def attention(spec: Any, prefix: str, self_attention: bool) -> None:
        q, k, v = (linear(common_spec.LinearSpec(), f"{prefix}/{p}_proj") for p in "qkv")
        if self_attention:
            fuse_linear(spec.linear[0], [q, k, v])
        else:
            fuse_linear(spec.linear[0], [q])
            fuse_linear(spec.linear[1], [k, v])
        linear(spec.linear[-1], f"{prefix}/out_proj")

    def layers(spec: Any, part: str) -> None:
        spec.scale_embeddings = math.sqrt(config["d_model"]) if config.get("scale_embedding") else 1.0
        spec.position_encodings.encodings = positions(config["max_position_embeddings"], config["d_model"])
        (spec.embeddings[0] if isinstance(spec.embeddings, list) else spec.embeddings).weight = vocab_rows(weights["shared"])
        for i, layer in enumerate(spec.layer):
            p = f"{part}/layers.{i}"
            attention(layer.self_attention, f"{p}/self_attn", True)
            norm(layer.self_attention.layer_norm, f"{p}/self_attn_layer_norm")
            if part == "decoder":
                attention(layer.attention, f"{p}/encoder_attn", False)
                norm(layer.attention.layer_norm, f"{p}/encoder_attn_layer_norm")
            linear(layer.ffn.linear_0, f"{p}/fc1")
            linear(layer.ffn.linear_1, f"{p}/fc2")
            norm(layer.ffn.layer_norm, f"{p}/final_layer_norm")

    # the last token is <pad>, added by Transformers to start the decoder: CTranslate2 starts from zero instead
    vocab = [t for t, _ in sorted(json.loads((src / "vocab.json").read_text(encoding="utf-8")).items(),
                                  key=lambda item: item[1])][:config["vocab_size"]]
    if vocab[-1] == "<pad>":
        vocab.pop()

    def vocab_rows(a: np.ndarray) -> np.ndarray:
        return a[:len(vocab)]

    activations = {"swish": common_spec.Activation.SWISH, "silu": common_spec.Activation.SWISH,
                   "relu": common_spec.Activation.RELU, "gelu": common_spec.Activation.GELU}
    spec = transformer_spec.TransformerSpec.from_config(
        (config["encoder_layers"], config["decoder_layers"]), config["encoder_attention_heads"], pre_norm=False,
        activation=activations[config["activation_function"]], layernorm_embedding=False)
    layers(spec.encoder, "encoder")
    layers(spec.decoder, "decoder")
    spec.decoder.start_from_zero_embedding = True
    spec.decoder.projection.weight = vocab_rows(weights["shared"])  # tied to the embeddings
    bias = weights.get("final_logits_bias", np.zeros(1)).reshape(-1)
    if bias.any():
        spec.decoder.projection.bias = vocab_rows(bias)
    spec.register_source_vocabulary(vocab)
    spec.register_target_vocabulary(vocab)
    spec.config.eos_token, spec.config.unk_token = "</s>", "<unk>"
    spec.config.decoder_start_token = "</s>"  # any token: the decoder starts from a zero embedding

    class Loaded(Converter):
        def _load(self) -> Any:
            return spec
    # half precision: the same translations as the original, at half the size (8-bit integers would change a
    # few words, e.g. "nauroi" -> "laughing" instead of "laughed")
    Loaded().convert(str(out), quantization="float16")
    for name in ("source.spm", "target.spm"):
        shutil.copy(src / name, out / name)


def positions(length: int, dim: int) -> np.ndarray:
    """Return Marian's sinusoidal position encodings: the sines in the first half, the cosines in the second.

    Parameters
    ----------
    length : int
        Number of positions.
    dim : int
        Size of an encoding.

    Returns
    -------
    numpy.ndarray
        ``(length, dim)``, float32.
    """
    angle = np.arange(length)[:, None] / np.power(10000, 2 * (np.arange(dim) // 2) / dim)[None, :]
    return np.concatenate([np.sin(angle[:, 0::2]), np.cos(angle[:, 1::2])], axis=1).astype(np.float32)
