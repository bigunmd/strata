"""Build the desktop and web icon set from the single Strata vector."""
from pathlib import Path
from struct import pack
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "assets/strata.svg"
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 180, 192, 256, 512, 1024)
ICNS = {
    "icp4": 16, "icp5": 32, "icp6": 64, "ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024,
    "ic11": 32, "ic12": 64, "ic13": 256, "ic14": 512,
}


def png(size):
    icon = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(SVG), size, size, True)
    return icon.save_to_bufferv("png", [], [])[1]


def ico(images, sizes):
    # ICO directories use zero to represent a 256-pixel dimension.
    header = pack("<HHH", 0, 1, len(sizes))
    cursor = 6 + 16 * len(sizes)
    for size in sizes:
        length = len(images[size])
        header += pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, length, cursor)
        cursor += length
    return header + b"".join(images[size] for size in sizes)


def icns(images):
    chunks = b"".join(pack(">4sI", name.encode(), 8 + len(images[size])) + images[size]
                      for name, size in ICNS.items())
    return pack(">4sI", b"icns", 8 + len(chunks)) + chunks


def build():
    output = ROOT / "build/icons"
    bundle = ROOT / "build/strata-icons.zip"
    output.mkdir(parents=True, exist_ok=True)
    images = {size: png(size) for size in SIZES}
    files = {
        "strata.svg": SVG.read_bytes(),
        "windows/strata.ico": ico(images, (16, 20, 24, 32, 40, 48, 64, 128, 256)),
        "macos/strata.icns": icns(images),
        "web/favicon.ico": ico(images, (16, 24, 32, 48)),
    }
    for size, data in images.items():
        files[f"linux/hicolor/{size}x{size}/apps/strata.png"] = data
        files[f"web/strata-{size}.png"] = data
    with ZipFile(bundle, "w") as archive:
        for name, data in files.items():
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    print(f"{bundle} ({len(files)} files)")


if __name__ == "__main__":
    build()
