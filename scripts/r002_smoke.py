"""Generate six synthetic pipeline checks offline. These carry no scoring labels."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from heuristicdoc.dev import fontpath


def generate(out: Path):
    face = str(fontpath())
    body = ImageFont.truetype(face, 36)
    math = ImageFont.truetype(face, 64)
    out.mkdir(parents=True, exist_ok=False)
    for split, lines, rows, equation in (
        ("warmup", ("The ferry leaves at dawn.", "Walk down the pier to the blue gate."),
         (("Route", "Stop"), ("Coastal", "Pier"), ("Valley", "Mill")), ("v", "d", "t")),
        ("smoke", ("The library opens after lunch.", "Return your books at the front desk."),
         (("Section", "Shelf"), ("History", "Oak"), ("Poetry", "Pine")), ("a", "v − u", "t")),
    ):
        folder = out / split
        folder.mkdir()

        def page():
            image = Image.new("RGB", (960, 540), "white")
            return image, ImageDraw.Draw(image)

        image, draw = page()
        draw.multiline_text((90, 160), "\n".join(lines), fill="black", font=body, spacing=24)
        image.save(folder / "01.png")

        image, draw = page()
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                x, y = 100 + 380 * j, 105 + 110 * i
                draw.rectangle((x, y, x + 380, y + 110), outline="black", width=3)
                draw.text((x + 190, y + 55), cell, fill="black", font=body, anchor="mm")
        image.save(folder / "02.png")

        image, draw = page()
        variable, numerator, denominator = equation
        draw.text((405, 270), variable + " =", fill="black", font=math, anchor="rm")
        draw.line((435, 270, 635, 270), fill="black", width=4)
        draw.text((535, 210), numerator, fill="black", font=math, anchor="mm")
        draw.text((535, 325), denominator, fill="black", font=math, anchor="mm")
        image.save(folder / "03.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/r002"))
    generate(parser.parse_args().out)
