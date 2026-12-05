"""Converting opus-mt models for CTranslate2, on a tiny random model (no network).
Run: uv run python tests/test_marian.py"""
import json
import tempfile
from pathlib import Path

import ctranslate2
import h5py
import numpy as np

from finnreader import marian

VOCAB = ["</s>", "<unk>", "▁talo", "▁on", "▁vanha", "<pad>"]  # Transformers adds <pad> last


def tiny_model(folder: Path, d: int = 8, ffn: int = 16) -> Path:
    """Write a 1-layer Marian model in the Hugging Face layout, with random TensorFlow weights."""
    rng = np.random.default_rng(0)
    config = dict(model_type="marian", d_model=d, encoder_layers=1, decoder_layers=1, encoder_attention_heads=2,
                  activation_function="swish", scale_embedding=True, max_position_embeddings=32, vocab_size=len(VOCAB),
                  share_encoder_decoder_embeddings=True)
    (folder / "config.json").write_text(json.dumps(config))
    (folder / "vocab.json").write_text(json.dumps({t: i for i, t in enumerate(VOCAB)}))
    for spm in ("source.spm", "target.spm"):
        (folder / spm).write_bytes(b"not read by the converter")
    with h5py.File(folder / "tf_model.h5", "w") as h5:
        def put(name, *shape):
            h5[name + ":0"] = rng.normal(size=shape).astype(np.float32)
        put("model/model.shared/model.shared/weight", len(VOCAB), d)
        put("final_logits_bias/final_logits_bias", 1, len(VOCAB))
        for part, attentions in (("encoder", ["self_attn"]), ("decoder", ["self_attn", "encoder_attn"])):
            p = f"model/tf_marian_mt_model/model/{part}/layers.0"
            for a in attentions:
                for proj in ("q_proj", "k_proj", "v_proj", "out_proj"):
                    put(f"{p}/{a}/{proj}/kernel", d, d)
                    put(f"{p}/{a}/{proj}/bias", d)
            for n in [f"{a}_layer_norm" for a in attentions] + ["final_layer_norm"]:
                put(f"{p}/{n}/gamma", d)
                put(f"{p}/{n}/beta", d)
            put(f"{p}/fc1/kernel", d, ffn), put(f"{p}/fc1/bias", ffn)
            put(f"{p}/fc2/kernel", ffn, d), put(f"{p}/fc2/bias", d)
    return folder


def test_convert_and_translate():
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "models" / "opus-mt-xx-yy"
    marian.convert(tiny_model(tmp), out)
    assert {"model.bin", "source.spm", "target.spm"} <= {p.name for p in out.iterdir()}
    vocab = json.loads((out / "shared_vocabulary.json").read_text())
    assert vocab == VOCAB[:-1]                                             # <pad> removed
    result = ctranslate2.Translator(str(out), compute_type="float32").translate_batch(
        [["▁talo", "▁on", "</s>"]], beam_size=2, max_decoding_length=5)
    assert all(t in vocab for t in result[0].hypotheses[0])                # it runs and speaks its vocabulary
    marian.CACHE = tmp / "models"
    assert marian.find("Helsinki-NLP/opus-mt-xx-yy") == out and marian.find(str(out)) == out
    assert marian.find("Helsinki-NLP/opus-mt-zz-yy") is None


def test_bad_names_never_touch_other_folders():
    tmp = Path(tempfile.mkdtemp())
    for name in ("..", "a/..", "a/.", "/etc", "a/b/c", "a/", ""):
        try:
            marian.download(name, tmp / "models")
            raise AssertionError(name)
        except ValueError:
            pass
    assert not (tmp / "models").exists()


def test_positions():
    p = marian.positions(3, 4)                                             # sines first, then cosines
    assert np.allclose(p[1], [np.sin(1), np.sin(1 / 100), np.cos(1), np.cos(1 / 100)]) and np.allclose(p[0], [0, 0, 1, 1])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
