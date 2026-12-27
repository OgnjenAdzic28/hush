"""A last resort for a search result that is a single drawn Unicode symbol.
Read only pixels captured from this Hush target. Never return click coordinates.
"""

from functools import cache
import unicodedata


@cache
def symbol(query):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    import cv2

    cv2.setNumThreads(1)
    font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109)
    data = Image.new("RGBA", (170, 170))
    draw = ImageDraw.Draw(data)
    draw.text((0, 0), unicodedata.lookup(query.upper()), font=font, embedded_color=True)
    if not data.getbbox():
        return None
    data = data.crop(data.getbbox())
    paper = Image.new("RGB", data.size, "white")
    paper.paste(data, mask=data.getchannel("A"))
    rgb = np.array(paper)
    if (rgb.max(axis=2) - rgb.min(axis=2)).max() < 80:
        return None
    return rgb


def similarity(frame, query):
    import cv2
    import numpy as np
    from PIL import Image

    template = symbol(query)
    if template is None:
        return 0.0
    with Image.open(frame) as image:
        seen = np.array(image.convert("RGB"))
    small = cv2.resize(seen, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    height, width = template.shape[:2]
    best = 0.0
    for size in (10, 12, 14, 16, 18, 20, 22, 24, 27, 30, 33, 36, 40, 44, 48, 54, 60):
        other = round(size * width / height)
        if size >= small.shape[0] or other >= small.shape[1]:
            break
        sample = cv2.resize(template, (other, size), interpolation=cv2.INTER_AREA)
        response = cv2.matchTemplate(small, sample, cv2.TM_CCOEFF_NORMED)
        best = max(best, float(np.max(response)))
    return round(best, 4)
