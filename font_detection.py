
import json
import os
import platform
import shutil
import subprocess
import unicodedata

from pathlib import Path
from fontTools.ttLib import TTFont, TTCollection


FONT_EXTENSIONS = {".ttf", ".otf", ".ttc", ".otc"}


def normalize_name(name):

    name = unicodedata.normalize("NFKC", name)

    return "".join(
        char for char in name.casefold()
        if char.isalnum()
    )


# --------------------------------
# Terminal font detection
# --------------------------------

def detect_terminal_font():

    if not shutil.which("fastfetch"):
        return None

    try:
        output = subprocess.check_output(
            [
                "fastfetch",
                "-s", "TerminalFont",
                "--logo", "none",
                "--format", "json"
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5
        )

        data = json.loads(output)

        for module in data:

            if module.get("type") == "TerminalFont":

                font = module.get("result", {}).get("font", {})

                if font.get("name"):
                    return font

    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    return None


# --------------------------------
# System font directories
# --------------------------------

def get_font_directories():

    system = platform.system()

    home = Path.home()

    if system == "Darwin":

        directories = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            home / "Library/Fonts"
        ]

    elif system == "Windows":

        windows = Path(
            os.environ.get("WINDIR", "C:/Windows")
        )

        local = Path(
            os.environ.get(
                "LOCALAPPDATA",
                str(home / "AppData/Local")
            )
        )

        directories = [
            windows / "Fonts",
            local / "Microsoft/Windows/Fonts"
        ]

    elif system == "Linux":

        directories = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            home / ".fonts",
            home / ".local/share/fonts"
        ]

        if os.environ.get("XDG_DATA_HOME"):
            directories.append(
                Path(os.environ["XDG_DATA_HOME"]) / "fonts"
            )

    else:

        directories = []

    return [
        directory
        for directory in directories
        if directory.is_dir()
    ]


# --------------------------------
# Font discovery
# --------------------------------

def iter_font_files():

    seen = set()

    for directory in get_font_directories():

        for root, dirs, files in os.walk(directory):

            for filename in files:

                path = Path(root) / filename

                if path.suffix.lower() not in FONT_EXTENSIONS:
                    continue

                try:
                    path = path.resolve()
                except OSError:
                    continue

                if path not in seen:

                    seen.add(path)

                    yield path


# --------------------------------
# Font metadata
# --------------------------------

def read_font_names(path):

    names = set()
    collection = None
    fonts = []

    try:

        if path.suffix.lower() in {".ttc", ".otc"}:

            collection = TTCollection(
                str(path),
                lazy=True
            )

            fonts = collection.fonts

        else:

            fonts = [
                TTFont(str(path), lazy=True)
            ]

        for font in fonts:

            if "name" not in font:
                continue

            for record in font["name"].names:

                # 1  = Family
                # 4  = Full name
                # 6  = PostScript name
                # 16 = Typographic family

                if record.nameID not in {1, 4, 6, 16}:
                    continue

                try:

                    name = record.toUnicode()

                    if name:
                        names.add(name)

                except UnicodeError:
                    continue

    except Exception:
        pass

    finally:

        if collection is not None:

            collection.close()

        else:

            for font in fonts:
                font.close()

    return names


# --------------------------------
# Font resolution
# --------------------------------

def resolve_font_path(name):

    if not name:
        return None

    name = str(name).strip().strip('"').strip("'")

    # Direct file path

    path = Path(name).expanduser()

    if path.is_file():
        return path.resolve()

    target = normalize_name(name)

    if not target:
        return None

    files = list(iter_font_files())

    # Fast search using filenames

    for path in files:

        if normalize_name(path.stem) == target:
            return path

    # Search using internal font metadata

    for path in files:

        names = read_font_names(path)

        normalized = {
            normalize_name(value)
            for value in names
        }

        if target in normalized:
            return path

    # Linux Fontconfig fallback
    if platform.system() == "Linux" and shutil.which("fc-match"):
        try:
            result = subprocess.check_output(
                ["fc-match", "-f", "%{file}", name],
                text=True,
                timeout=5
            ).strip()

            path = Path(result)

            if path.is_file():
                return path.resolve()

        except (OSError, subprocess.SubprocessError):
            pass
    return None


# --------------------------------
# Interactive selection
# --------------------------------

def select_font():

    detected = detect_terminal_font()

    default_path = None

    if detected:

        name = detected["name"]

        default_path = resolve_font_path(name)

        print(
            "Detected terminal font:",
            detected.get("pretty") or name
        )

    else:

        print("Unable to detect terminal font.")

    if default_path:

        print(f"Font file: {default_path}")

        prompt = f"Font [{detected['name']}]: "

    else:

        prompt = "Font name or path: "

    while True:

        value = input(prompt).strip()

        if not value and default_path:
            return str(default_path)

        path = resolve_font_path(value)

        if path:

            print(f"Selected font: {path}")

            return str(path)

        print("Font not found. Try another name or path.")


# --------------------------------
# Standalone test
# --------------------------------

if __name__ == "__main__":

    path = select_font()

    print(f"\nResolved font: {path}")
