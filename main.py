
import argparse
import math
import shutil
import unicodedata
from pathlib import Path

import cv2
import numpy as np
import regex

from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTCollection, TTFont
from tqdm import tqdm
from wcwidth import wcwidth

from font_detection import select_font, resolve_font_path

EMOJI_PATTERN = regex.compile(
    r"\p{Emoji_Presentation}|\p{Extended_Pictographic}"
)

STYLES = [
    ("regular", "0", False, False),
    ("bold", "1", False, False),
    ("italic", "3", False, False),
    ("bold italic", "1;3", False, False),

    ("regular", "4", True, False),
    ("regular", "9", False, True),

    ("bold", "1;4", True, False),
    ("bold", "1;9", False, True),

    ("italic", "3;4", True, False),
    ("italic", "3;9", False, True),

    ("regular", "4;9", True, True),
]


# --------------------------------
# Font loading
# --------------------------------

def load_font(path):

    path = Path(path).expanduser()

    if not path.is_file():
        raise ValueError(f"Font not found: {path}")

    extension = path.suffix.lower()

    if extension in (".ttc", ".otc"):
        collection = TTCollection(str(path))
        fonts = collection.fonts

    elif extension in (".ttf", ".otf"):
        fonts = [TTFont(str(path))]

    else:
        raise ValueError("Unsupported font format")

    faces = {}

    for index, font in enumerate(fonts):

        style = font["name"].getDebugName(2) or ""

        style = style.lower()

        bold = "bold" in style
        italic = "italic" in style or "oblique" in style

        if bold and italic:
            name = "bold italic"
        elif bold:
            name = "bold"
        elif italic:
            name = "italic"
        else:
            name = "regular"

        if name not in faces:
            faces[name] = {
                "index": index,
                "cmap": font.getBestCmap() or {},
            }

    if "regular" not in faces:
        raise ValueError("No regular font face found")

    family = fonts[
        faces["regular"]["index"]
    ]["name"].getDebugName(1)

    print(f"Font: {family}")
    print(f"Styles: {', '.join(faces)}")

    return str(path), faces


# --------------------------------
# Character selection
# --------------------------------

def get_characters(faces):

    supported = faces["regular"]["cmap"]

    chars = " " + "".join(
        chr(codepoint)
        for codepoint in sorted(supported)
        if unicodedata.category(chr(codepoint))[0] in "LNPS"
        and wcwidth(chr(codepoint)) == 1
        and not EMOJI_PATTERN.fullmatch(chr(codepoint))
    )

    chars = "".join(dict.fromkeys(chars))

    print(f"Available characters: {len(chars)}")

    return chars


# --------------------------------
# Font geometry
# --------------------------------

def get_cell_ratio(path, faces):

    font = ImageFont.truetype(
        path,
        128,
        index=faces["regular"]["index"]
    )

    ascent, descent = font.getmetrics()

    width = font.getlength("M")
    height = ascent + descent

    if width <= 0:
        raise ValueError("Invalid font metrics")

    return height / width


# --------------------------------
# Template generation
# --------------------------------

def generate_templates(
    path,
    faces,
    characters,
    cell_w,
    cell_h
):

    chars = []
    styles = []
    masks = []

    seen = set()

    fonts = {}

    # Select a font size matching the cell width.

    reference = ImageFont.truetype(
        path,
        128,
        index=faces["regular"]["index"]
    )

    reference_width = reference.getlength("M")

    font_size = max(
        1,
        round(128 * cell_w / reference_width)
    )

    for name, face in faces.items():

        fonts[name] = ImageFont.truetype(
            path,
            font_size,
            index=face["index"]
        )

    available_styles = [
        style
        for style in STYLES
        if style[0] in fonts
    ]

    total = len(characters) * len(available_styles)

    with tqdm(total=total, desc="Templates") as progress:

        for name, ansi, underline, strike in available_styles:

            font = fonts[name]
            cmap = faces[name]["cmap"]

            ascent, descent = font.getmetrics()

            baseline = round(
                (cell_h - ascent - descent) / 2 + ascent
            )

            thickness = max(1, round(cell_h / 16))

            for char in characters:

                progress.update(1)

                if ord(char) not in cmap and char != " ":
                    continue

                image = Image.new(
                    "L",
                    (cell_w, cell_h),
                    0
                )

                draw = ImageDraw.Draw(image)

                advance = font.getlength(char)

                x = (cell_w - advance) / 2

                draw.text(
                    (x, baseline),
                    char,
                    font=font,
                    fill=255,
                    anchor="ls"
                )

                if underline:

                    line_y = min(
                        cell_h - 1,
                        max(0, baseline + thickness)
                    )

                    draw.line(
                        [(0, line_y), (cell_w - 1, line_y)],
                        fill=255,
                        width=thickness
                    )

                if strike:

                    line_y = max(
                        0,
                        min(
                            cell_h - 1,
                            round(baseline - ascent * 0.35)
                        )
                    )

                    draw.line(
                        [(0, line_y), (cell_w - 1, line_y)],
                        fill=255,
                        width=thickness
                    )

                mask = np.array(image) > 127

                key = mask.tobytes()

                if key in seen:
                    continue

                seen.add(key)

                chars.append(char)
                styles.append(ansi)
                masks.append(mask)

    if not masks:
        raise RuntimeError("No valid glyph templates")

    masks = np.array(masks, dtype=bool)

    print(f"Unique templates: {len(chars)}")

    return {
        "chars": chars,
        "styles": styles,
        "masks": masks,
        "fg": masks.reshape(
            len(masks), -1
        ).astype(np.float32),

        "space_index": chars.index(" "),
    }


# --------------------------------
# Glyph matching
# --------------------------------

def best_match(block, templates):

    pixels = block.reshape(-1, 3).astype(np.float32)

    if len(pixels) < 2 or np.all(pixels == pixels[0]):

        color = pixels.mean(axis=0).round().astype(np.uint8)

        return templates["space_index"], color, color

    # RGB clustering

    _, labels, colors = cv2.kmeans(
        pixels,
        2,
        None,
        (
            cv2.TERM_CRITERIA_EPS
            + cv2.TERM_CRITERIA_MAX_ITER,
            20,
            0.1
        ),
        3,
        cv2.KMEANS_PP_CENTERS
    )

    target = labels.ravel().astype(np.float32)

    # Classification confidence

    d0 = np.sum((pixels - colors[0]) ** 2, axis=1)
    d1 = np.sum((pixels - colors[1]) ** 2, axis=1)

    confidence = np.abs(d0 - d1)

    confidence /= max(confidence.max(), 1e-6)

    # Weighted Hamming distance

    scores = (
        templates["fg"] @ ((1 - 2 * target) * confidence)
        + np.sum(target * confidence)
    )

    # Inverted foreground/background

    inverse_scores = confidence.sum() - scores

    normal_index = int(np.argmin(scores))
    inverse_index = int(np.argmin(inverse_scores))

    if scores[normal_index] <= inverse_scores[inverse_index]:

        index = normal_index
        fg = colors[1]
        bg = colors[0]

    else:

        index = inverse_index
        fg = colors[0]
        bg = colors[1]

    return (
        index,
        fg.round().clip(0, 255).astype(np.uint8),
        bg.round().clip(0, 255).astype(np.uint8)
    )


# --------------------------------
# Image conversion
# --------------------------------

def process_image(
    image_path,
    font_path,
    columns,
    output_path,
    cell_ratio=None
):

    image_path = Path(image_path).expanduser()

    img = cv2.imread(str(image_path))

    if img is None:
        raise ValueError(f"Unable to read image: {image_path}")

    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

    height, width = img.shape[:2]

    font_path, faces = load_font(font_path)

    characters = get_characters(faces)

    if cell_ratio is None:
        cell_ratio = get_cell_ratio(font_path, faces)

    # Cell dimensions

    cols = columns

    cell_w = max(
        1,
        math.ceil(width / cols)
    )

    cell_h = max(
        1,
        round(cell_w * cell_ratio)
    )

    rows = max(
        1,
        round(height / width * cols / (cell_h / cell_w))
    )

    new_width = cols * cell_w
    new_height = rows * cell_h

    print(f"Cell ratio: {cell_ratio:.2f}")
    print(f"Cell size: {cell_w} x {cell_h}")
    print(f"Grid: {cols} x {rows}")
    print(f"Total cells: {cols * rows}")

    img = cv2.resize(
        img,
        (new_width, new_height),
        interpolation=(
            cv2.INTER_AREA
            if new_width <= width and new_height <= height
            else cv2.INTER_CUBIC
        )
    )

    templates = generate_templates(
        font_path,
        faces,
        characters,
        cell_w,
        cell_h
    )

    # ANSI rendering

    output_path = Path(output_path).expanduser()

    with open(output_path, "w", encoding="utf-8") as output:

        for y in tqdm(
            range(0, new_height, cell_h),
            desc="Rendering",
            unit="row"
        ):

            row = []

            for x in range(0, new_width, cell_w):

                block = img[
                    y:y + cell_h,
                    x:x + cell_w
                ]

                index, fg, bg = best_match(
                    block,
                    templates
                )

                char = templates["chars"][index]
                style = templates["styles"][index]

                row.append(
                    f"\033[0;{style};"
                    f"38;2;{fg[0]};{fg[1]};{fg[2]};"
                    f"48;2;{bg[0]};{bg[1]};{bg[2]}m"
                    f"{char}"
                )

            output.write(
                "".join(row) + "\033[0m\n"
            )

    print(f"\nSaved: {output_path.resolve()}")


# --------------------------------
# Command-line interface
# --------------------------------

def main():

    parser = argparse.ArgumentParser(
        prog="ligne",
        description="Unicode and ANSI image renderer"
    )

    parser.add_argument(
        "image",
        nargs="?",
        help="Input image"
    )

    parser.add_argument(
        "-f", "--font",
        help="Path to a monospaced font"
    )

    parser.add_argument(
        "-c", "--columns",
        type=int,
        help="Output width in characters"
    )

    parser.add_argument(
        "-o", "--output",
        default="output.ansi",
        help="Output file (default: output.ansi)"
    )

    parser.add_argument(
        "--cell-ratio",
        type=float,
        help="Override automatic font aspect ratio"
    )

    args = parser.parse_args()

    terminal_width = shutil.get_terminal_size(
        fallback=(80, 24)
    ).columns

    default_columns = max(1, terminal_width - 1)

    print("\nLIGNE — Unicode image renderer\n")

    try:

        if args.font is None:

            font_path = select_font()

        else:

            font_path = resolve_font_path(args.font)

            if font_path is None:
                raise ValueError(f"Font not found: {args.font}")

        image_path = args.image

        if image_path is None:
            image_path = input("Image path: ").strip()

        columns = args.columns

        if columns is None:

            value = input(
                f"Columns [{default_columns}]: "
            ).strip()

            columns = int(value) if value else default_columns

        if columns <= 0:
            raise ValueError("Columns must be positive")

        if args.cell_ratio is not None:

            if not math.isfinite(args.cell_ratio) or args.cell_ratio <= 0:
                raise ValueError("Cell ratio must be positive and finite")

        if not font_path or not image_path:
            raise ValueError("Font and image are required")

        process_image(
            image_path,
            font_path,
            columns,
            args.output,
            args.cell_ratio
        )

    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130

    except Exception as error:
        print(f"\nError: {error}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
