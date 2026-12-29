from pathlib import Path

from PIL import Image, ImageDraw


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    output = root / "frontend" / "src-tauri" / "icons" / "icon.ico"
    output.parent.mkdir(parents=True, exist_ok=True)

    image = Image.new("RGBA", (256, 256), (8, 10, 15, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse((18, 18, 238, 238), outline=(178, 32, 43, 255), width=9)
    draw.ellipse((49, 49, 207, 207), outline=(104, 20, 31, 255), width=5)
    draw.ellipse((91, 91, 165, 165), fill=(178, 32, 43, 255))
    draw.ellipse((112, 112, 144, 144), fill=(8, 10, 15, 255))
    for angle in (0, 120, 240):
        import math
        radians = math.radians(angle)
        cx, cy = 128, 128
        x1 = cx + math.cos(radians) * 66
        y1 = cy + math.sin(radians) * 66
        x2 = cx + math.cos(radians + 0.42) * 94
        y2 = cy + math.sin(radians + 0.42) * 94
        draw.ellipse((x1 - 8, y1 - 8, x1 + 8, y1 + 8), fill=(220, 54, 66, 255))
        draw.line((x1, y1, x2, y2), fill=(220, 54, 66, 255), width=9)
    image.save(output, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Generated {output}")


if __name__ == "__main__":
    main()
