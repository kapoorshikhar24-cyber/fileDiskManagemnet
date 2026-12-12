"""
Generate Windows Icon (.ico) and PNG for Windows Drive Space Manager.
Creates multi-resolution ICO (256, 128, 64, 48, 32, 16) with Fluent dark styling.
"""

from pathlib import Path
from PIL import Image, ImageDraw

def create_app_icon(output_ico: Path, output_png: Path):
    output_ico.parent.mkdir(parents=True, exist_ok=True)
    
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 1. Outer rounded chassis (Dark metallic slate)
    margin = 16
    chassis_box = [margin, margin, size - margin, size - margin]
    radius = 36
    draw.rounded_rectangle(chassis_box, radius=radius, fill=(28, 32, 44, 255), outline=(58, 68, 88, 255), width=5)

    # 2. Drive platter / interior window (Deep obsidian)
    inner_box = [margin + 16, margin + 16, size - margin - 16, size - margin - 50]
    draw.rounded_rectangle(inner_box, radius=20, fill=(16, 18, 26, 255), outline=(42, 50, 68, 255), width=3)

    # 3. Disk Rings (Storage intelligence visualization)
    cx, cy = size // 2, (inner_box[1] + inner_box[3]) // 2
    for r, col, w in [(60, (0, 120, 215, 70), 3), (45, (0, 164, 239, 120), 4), (30, (0, 212, 255, 200), 5), (14, (255, 255, 255, 240), 6)]:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)
    draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(0, 212, 255, 255))

    # 4. Storage Bar (Capacity Meter)
    bar_y = size - margin - 34
    bar_h = 14
    bar_box = [margin + 20, bar_y, size - margin - 20, bar_y + bar_h]
    draw.rounded_rectangle(bar_box, radius=7, fill=(35, 42, 56, 255))
    
    # Storage used fill (Fluent Cyan-to-Blue gradient appearance)
    used_width = int((size - 2 * margin - 40) * 0.72)
    used_box = [margin + 20, bar_y, margin + 20 + used_width, bar_y + bar_h]
    draw.rounded_rectangle(used_box, radius=7, fill=(0, 180, 240, 255))

    # 5. Activity Status LED (Glow green)
    led_x = size - margin - 26
    led_y = margin + 26
    draw.ellipse([led_x - 5, led_y - 5, led_x + 5, led_y + 5], fill=(16, 185, 129, 255), outline=(52, 211, 153, 200), width=2)

    # Save PNG
    img.save(output_png, format="PNG")
    print(f"Saved PNG to {output_png}")

    # Generate ICO with standard Windows icon sizes
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    icon_images = [img.resize(s, Image.Resampling.LANCZOS) for s in sizes]
    icon_images[0].save(output_ico, format="ICO", sizes=sizes, append_images=icon_images[1:])
    print(f"Saved ICO to {output_ico}")

if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parents[1]
    ico_dest = base_dir / "apps" / "desktop" / "resources" / "icon.ico"
    png_dest = base_dir / "apps" / "desktop" / "resources" / "icon.png"
    create_app_icon(ico_dest, png_dest)

