# FANSI

FANSI is a Python tool that converts images into colored Unicode text using ANSI escape sequences.

Unlike conventional ASCII art, FANSI selects characters based on their actual graphical shape rather than their brightness. Each character uses two RGB colors: a foreground color and a background color.

The generated file can be displayed directly in a compatible terminal.

![FANSI demonstration](examples/demo.png)

## Features

- 24-bit RGB foreground and background colors.
- Dynamic glyph extraction from font files.
- Support for TTF, OTF, TTC and OTC fonts.
- Bold, italic, underline and strikethrough support.
- Automatic terminal font detection using Fastfetch.
- Automatic terminal width detection.
- Configurable output resolution.
- Interactive and command-line interfaces.
- No graphical terminal protocol required.

## Installation

Clone the repository:

```bash
git clone https://github.com/mh6woo/FANSI.git
cd FANSI
```

Create a virtual environment:

```bash
python3 -m venv .venv
```

Activate it on macOS or Linux:

```bash
source .venv/bin/activate
```

On Windows:

```powershell
.venv\Scripts\activate
```

Install the dependencies:

```bash
pip install -r requirements.txt
```

Fastfetch is optional but recommended for automatic terminal font detection.

## Usage

### Interactive mode

```bash
python main.py
```

FANSI prompts for the font, input image and number of columns. When available, the detected terminal font and terminal width are used as default values.

### Command-line mode

```bash
python main.py image.jpg --font Menlo --columns 120
```

### Display the result

```bash
cat output.ansi
```

### Options

| Option | Description |
|---|---|
| `-f`, `--font` | Font name or file path |
| `-c`, `--columns` | Output width in characters |
| `-o`, `--output` | Output file path |
| `--cell-ratio` | Override the automatic cell aspect ratio |
| `-h`, `--help` | Display available options |

## How it works

FANSI divides the input image into rectangular cells, each corresponding to one terminal character.

For each cell:

1. RGB pixels are grouped into two clusters using K-means.
2. A binary mask is generated from the cluster assignments.
3. Classification confidence is computed for each pixel.
4. The mask is compared against pre-rendered font glyphs using a weighted Hamming distance.
5. Both foreground and background assignments are evaluated.
6. The best character, style and color combination is encoded using ANSI escape sequences.

Glyph templates are generated dynamically from the selected font. Identical masks are removed to reduce redundant computations.

## Comparison

Both outputs below use the same character grid dimensions. The first is traditional Pixel Art and the other uses the FANSI algorithm.

![Pixel art and FANSI comparison](examples/comparison.png)

## Compatibility

FANSI requires a terminal supporting Unicode and ANSI truecolor escape sequences.

| Platform | Status |
|---|---|
| macOS | Tested |
| Linux | Experimental |
| Windows | Experimental |

Rendering accuracy depends on the terminal emulator, font, font metrics and supported ANSI styles.

For best results, use the same font for generation and display.

High output resolutions may affect terminal performance.

## License

MIT