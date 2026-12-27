# Find a control in a screenshot

When the accessibility tree has no useful name, a planner can ask this
experiment for one point in an RGB image. It runs locally on Apple silicon
with [GoClick-Base](https://huggingface.co/HongxinLi/GoClick-Base/tree/05633a495f9d2ce823372d0c7fd9b0b4bb67c6fa).
Hush and Voice never load it. The model sees only the supplied screenshot
and target description.

The model produces a guess even when a control is absent or obscured. Verify
the app, bounds, identity and current state before acting. Never authorize a
click based on a point alone. A point is in **image pixels**, measured from
the top left. Window offsets, display scale and cropping are the caller's
responsibility.

## Prepare once

Run from `model/` in a separate Python 3.12 environment. The versions below
were used on an M4 Pro. The two public data files must match the pinned
hashes. The converter reads safetensors and the tokenizer without importing
downloaded Python code. Use a new directory for the converted files.

```sh
python -m pip install mlx==0.33.0 numpy==2.5.5 Pillow==13.0.0 tokenizers==0.22.2 huggingface_hub
store=$(mktemp -d)
hf download HongxinLi/GoClick-Base model.safetensors tokenizer.json \
  --revision 05633a495f9d2ce823372d0c7fd9b0b4bb67c6fa --local-dir "$store/base"
../scripts/quiet python -m vision.assets "$store/base" "$store/local"
../scripts/quiet python -m vision "$store/local" screenshot.png "the search field"
```

The command prints the image size and a suggested x, y point as JSON. It
takes an upright PNG or JPEG. The input must fit within 32 megapixels. The
combined image and instruction must fit the model's 1,024 token context.
Inference uses a 768 by 768 image, packed 8-bit linear weights and two
coordinate predictions. The converted weights take about 255 MB on disk.
The vision layers expand in memory at startup.

## Keep the CLI running

For repeated requests, start one worker from `model/`. Give it the path
where your agent saves its screenshot. Use a private directory and a
regular file. The worker reads that single path and never calls Hush.

```sh
../scripts/quiet python -m vision "$store/local" "$store/screen.png" --stream
```

Send one JSON object per line and read one reply before continuing.

1. Write the new screenshot and send `{"observe":true}`. The reply
   contains a fresh `frame` ID and the `image_size` in pixels.
2. Send `{"frame":"ID","target":"the search field"}` with that ID.
   The reply gives the same ID, image size and one proposed `point`.
   You can ask about other targets on that same screen.
3. Send `{"discard":true}` when the view changes. The reply is
   `{"discarded":true}`. Capture a fresh screenshot before continuing.
   Closing standard input ends the worker.

The worker checks the file for changes before and after each prediction.
It cannot detect changes in the app itself. Each observation replaces the
previous one. An invalid request, missing file or stale ID returns `null`
and drops the current frame. Each UTF-8 request may use up to 32 KiB,
including its newline.

## Reuse an unchanged observation

```python
from pathlib import Path
from PIL import Image
from vision import Grounder


def locate_fields(model_directory, image_path):
    model = Grounder(Path(model_directory))
    with Image.open(image_path) as image:
        frame = model.observe(image.convert("RGB"))
    return frame.locate("Origin"), frame.locate("Destination")
```

Keep the model loaded. Obtain a fresh observation after every interface
change. Reusing the frame across clicks risks stale coordinates.

## Check the result

From `model/`, run the contract tests in the background. These need neither
a GPU nor a model download.

```sh
../scripts/quiet python -m unittest vision.test_vision
```

To check the real model, convert the pinned files and run the example on a
screenshot you own. Verify that each point lands inside the requested
control. An in-bounds point alone can still select the wrong control.
