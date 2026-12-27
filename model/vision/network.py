"""Local MLX inference for the fixed GoClick-Base architecture."""

import math

import mlx.core as mx
import numpy as np
from mlx import nn
from PIL import Image

from .assets import BASE, START, tokenizer


class Network:
    def __init__(self, folder):
        self.tok = tokenizer(folder / "tokenizer.json")
        self.w, metadata = mx.load(
            str(folder / "model.safetensors"), return_metadata=True
        )
        if metadata.get("goclick") != BASE:
            raise ValueError(
                "Run python -m vision.assets on the pinned GoClick-Base files"
            )
        # Reuse expanded matrices on long image sequences. Short text
        # projections and the embedding table stay packed.
        for key in list(self.w):
            if not key.startswith("vision_tower.") or not key.endswith(".scales"):
                continue
            stem = key.removesuffix(".scales")
            self.w[stem + ".weight"] = mx.dequantize(
                self.w[stem + ".weight"],
                self.w.pop(key),
                self.w.pop(stem + ".biases"),
                group_size=64,
                bits=8,
                dtype=mx.float16,
            )
        raw = np.arange(256, dtype=np.float32)[:, None] / np.float32(255)
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        self.palette = mx.array((raw - mean) / std, dtype=mx.float16)
        self.prefix = self.emb(mx.array([[2, 0, self.tok.token_to_id("(")]]))
        self.comma = mx.array([[self.tok.token_to_id(",")]])
        mx.eval(self.w, self.palette, self.prefix, self.comma)

    def norm(self, x, stem):
        return mx.fast.layer_norm(
            x, self.w[stem + ".weight"], self.w[stem + ".bias"], 1e-5
        )

    def multiply(self, x, stem):
        w = self.w[stem + ".weight"]
        if stem + ".scales" in self.w:
            return mx.quantized_matmul(
                x,
                w,
                scales=self.w[stem + ".scales"],
                biases=self.w[stem + ".biases"],
                transpose=True,
                group_size=64,
                bits=8,
            )
        return x @ w.T

    def fc(self, x, stem):
        return self.multiply(x, stem) + self.w[stem + ".bias"]

    def conv(self, x, stem, stride=1, pad=1, groups=1):
        return (
            mx.conv2d(
                x, self.w[stem + ".weight"], stride=stride, padding=pad, groups=groups
            )
            + self.w[stem + ".bias"]
        )

    def block(self, x, stem, spatial):
        b, h, w, c = x.shape
        x = x + self.conv(x, stem + ".conv1.fn.dw", groups=c)
        attn = stem + (".window_attn" if spatial else ".channel_attn")
        u = self.norm(x, attn + ".norm")
        if spatial:
            # All stages are divisible by 12 when the source side is 768.
            u = (
                u.reshape(b, h // 12, 12, w // 12, 12, c)
                .transpose(0, 1, 3, 2, 4, 5)
                .reshape(-1, 144, c)
            )
        else:
            u = u.reshape(b, h * w, c)
        m, n, _ = u.shape
        q, k, v = (
            self.fc(u, attn + ".fn.qkv")
            .reshape(m, n, 3, c // 32, 32)
            .transpose(2, 0, 3, 1, 4)
        )
        if spatial:
            y = mx.fast.scaled_dot_product_attention(q, k, v, scale=1 / math.sqrt(32))
        else:
            a = mx.softmax(
                (q.swapaxes(-1, -2) * (n ** (-0.5))) @ k, axis=-1, precise=True
            )
            y = v @ a.swapaxes(-1, -2)
        y = self.fc(y.transpose(0, 2, 1, 3).reshape(m, n, c), attn + ".fn.proj")
        if spatial:
            y = y.reshape(b, h // 12, w // 12, 12, 12, c).transpose(0, 1, 3, 2, 4, 5)
        x = x + y.reshape(b, h, w, c)
        x = x + self.conv(x, stem + ".conv2.fn.dw", groups=c)
        f = stem + ".ffn.fn.net"
        y = self.fc(self.norm(x, stem + ".ffn.norm"), f + ".fc1")
        return x + self.fc(nn.gelu(y), f + ".fc2")

    def encode_array(self, pixels):
        x = pixels
        for stage, depth in enumerate((1, 1, 9, 1)):
            conv = "vision_tower.convs." + str(stage)
            if stage:
                x = self.conv(self.norm(x, conv + ".norm"), conv + ".proj", stride=2)
            else:
                x = self.norm(
                    self.conv(x, conv + ".proj", stride=4, pad=3), conv + ".norm"
                )
            for block in range(depth):
                stem = f"vision_tower.blocks.{stage}.{block}"
                x = self.block(x, stem + ".spatial_block", True)
                x = self.block(x, stem + ".channel_block", False)
        b, h, w, c = x.shape
        col = self.w["image_pos_embed.column_embeddings.weight"][:w]
        row = self.w["image_pos_embed.row_embeddings.weight"][:h]
        p = mx.concatenate(
            [
                mx.broadcast_to(col[None], (h, w, c // 2)),
                mx.broadcast_to(row[:, None], (h, w, c // 2)),
            ],
            axis=2,
        )
        x = (x + p).reshape(b, h * w, c) + self.w[
            "visual_temporal_embed.pos_idx_to_embed"
        ][0]
        x = mx.concatenate([x.mean(axis=1, keepdims=True), x], axis=1)
        return self.norm(x @ self.w["image_projection"], "image_proj_norm")

    def encode(self, rgb):
        image = rgb.resize((768, 768), Image.Resampling.BICUBIC)
        values = mx.array(np.asarray(image, dtype=np.uint8))
        channels = mx.take_along_axis(self.palette, values.reshape(-1, 3), axis=0)
        encoded = self.encode_array(channels.reshape(1, 768, 768, 3))
        mx.eval(encoded)
        return encoded

    def emb(self, ids):
        name = "language_model.model.shared"
        w = self.w[name + ".weight"][ids]
        return mx.dequantize(
            w,
            self.w[name + ".scales"][ids],
            self.w[name + ".biases"][ids],
            group_size=64,
            bits=8,
        )

    def attention(self, x, name, source=None, cache=None, causal=False):
        heads = 12

        def project(a, key):
            return (
                self.fc(a, name + "." + key + "_proj")
                .reshape(a.shape[0], -1, heads, 64)
                .transpose(0, 2, 1, 3)
            )

        q = project(x, "q")
        stored = cache.get(name) if cache is not None else None
        if stored and source is not None:
            k, v = stored
        else:
            base = x if source is None else source
            k, v = project(base, "k"), project(base, "v")
            if stored:
                k = mx.concatenate((stored[0], k), axis=2)
                v = mx.concatenate((stored[1], v), axis=2)
            if cache is not None:
                cache[name] = (k, v)
        mask = "causal" if causal and x.shape[1] > 1 else None
        y = mx.fast.scaled_dot_product_attention(q, k, v, scale=0.125, mask=mask)
        y = self.fc(y.transpose(0, 2, 1, 3).reshape(x.shape), name + ".out_proj")
        return self.norm(x + y, name + "_layer_norm")

    def text(self, x, source=None, cache=None, offset=0):
        decoder = source is not None
        root = "language_model.model." + ("decoder" if decoder else "encoder")
        t = offset + 2
        x = self.norm(
            x + self.w[root + ".embed_positions.weight"][t : t + x.shape[1]],
            root + ".layernorm_embedding",
        )
        for layer in range(6):
            stem = root + ".layers." + str(layer)
            x = self.attention(x, stem + ".self_attn", cache=cache, causal=decoder)
            if decoder:
                x = self.attention(x, stem + ".encoder_attn", source, cache)
            y = self.fc(nn.gelu(self.fc(x, stem + ".fc1")), stem + ".fc2")
            x = self.norm(x + y, stem + ".final_layer_norm")
        return x

    def condition(self, vision, request):
        prompt = f"Where is the {request} element? (Output the center coordinates of the target)"
        ids = self.tok.encode(prompt).ids
        if len(ids) + vision.shape[1] > 1024:
            raise ValueError("Input too long")
        return self.text(mx.concatenate([vision, self.emb(mx.array([ids]))], axis=1))

    def position(self, hidden):
        logits = (hidden[:, -1, :] @ self.w["xy"].T + self.w["bias"]).astype(mx.float32)
        return mx.argmax(logits, axis=-1, keepdims=True).astype(mx.int32), mx.all(
            mx.isfinite(logits)
        )

    def point(self, vision, request):
        # The answer format is fixed. Predict x, then condition y on x,
        # reusing attention for both the image and the opening tokens.
        source = self.condition(vision, request)
        cache = {}
        x, finite_x = self.position(self.text(self.prefix, source, cache))
        sep = self.emb(mx.concatenate((x + START, self.comma), axis=1))
        y, finite_y = self.position(
            self.text(sep, source, cache, offset=self.prefix.shape[1])
        )
        mx.eval(x, y, finite_x, finite_y)
        if not (finite_x.item() and finite_y.item()):
            raise ValueError("Non-finite coordinates")
        return x.item(), y.item()
