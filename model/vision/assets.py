"""Prepare a local copy of GoClick-Base without loading any repository code."""

import hashlib
import json
from pathlib import Path

BASE = "05633a495f9d2ce823372d0c7fd9b0b4bb67c6fa"
MODEL_SHA = "8c122bc1ddbf188b1fe00dc1be2c3a4a92b93ee022570f790fcd8e94aab13907"
TOKEN_SHA = "847bbeab6174d66a88898f729d52fa8d355fafe1bea101cf960dd404581df70e"
START = 50269
END = START + 1000


def verify(file: Path, digest: str) -> None:
    with file.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Expected GoClick-Base {BASE} for {file.name}")


def tokenizer(source: Path):
    from tokenizers import Tokenizer

    verify(source, TOKEN_SHA)
    raw = json.loads(source.read_bytes())
    raw["model"]["type"] = "BPE"
    tok = Tokenizer.from_str(json.dumps(raw))
    # Florence reserves four output tokens before the 1,000 location bins.
    tok.add_special_tokens(["<od>", "</od>", "<ocr>", "</ocr>"])
    tok.add_special_tokens([f"<loc_{i}>" for i in range(1000)])
    if tok.token_to_id("<loc_0>") != START or tok.token_to_id("<loc_999>") != END - 1:
        raise ValueError("Unexpected coordinate vocabulary")
    return tok


def convert(source: Path, destination: Path) -> None:
    """Keep decoder weights for two coordinates, packing linear layers in groups of 64."""
    model = source / "model.safetensors"
    tokens = source / "tokenizer.json"
    verify(model, MODEL_SHA)
    verify(tokens, TOKEN_SHA)
    destination.mkdir(exist_ok=False)
    import mlx.core as mx

    output = {}
    for name, weight in mx.load(str(model)).items():
        x = weight.astype(mx.float16)
        if name == "language_model.lm_head.weight":
            output["xy"] = x[START:END]
        elif name == "language_model.final_logits_bias":
            output["bias"] = x[:, START:END]
        elif "decoder.embed_positions" in name:
            output[name] = x[:12]
        elif "visual_temporal_embed" in name:
            output[name] = x[:1]
        elif x.ndim == 4:
            output[name] = x.transpose(0, 2, 3, 1)
        elif (
            name.endswith(".weight")
            and x.ndim == 2
            and x.shape[1] % 64 == 0
            and "positions" not in name
            and not name.startswith("image_pos_embed")
        ):
            prefix = name.removesuffix("weight")
            q, scales, biases = mx.quantize(x, group_size=64, bits=8)
            mx.eval(q, scales, biases)
            output[name] = q
            output[prefix + "scales"] = scales
            output[prefix + "biases"] = biases
        else:
            output[name] = x

    mx.eval(output)
    (destination / "tokenizer.json").write_bytes(tokens.read_bytes())
    mx.save_safetensors(
        str(destination / "model.safetensors"), output, metadata={"goclick": BASE}
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    convert(args.source, args.destination)
