"""Desenha o ícone do Snapdesk (quatro 'janelas' em grade). Só depende do Pillow."""

from __future__ import annotations

from PIL import Image, ImageDraw

BLUE = (59, 130, 246, 255)


def make_icon(size: int = 64) -> Image.Image:
    # Desenha em 4x e reduz, para as bordas ficarem suaves.
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad, gap = big * 0.06, big * 0.09
    half = (big - 2 * pad - gap) / 2
    radius = big * 0.09
    for col in range(2):
        for row in range(2):
            x = pad + col * (half + gap)
            y = pad + row * (half + gap)
            d.rounded_rectangle([x, y, x + half, y + half], radius=radius, fill=BLUE)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    # python -m snapdesk.icon PASTA  -> gera snapdesk.ico e snapdesk.png
    import sys
    from pathlib import Path

    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    make_icon(256).save(out / "snapdesk.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    make_icon(512).save(out / "snapdesk.png")
    # Imagens do assistente de instalação (Inno Setup usa BMP)
    small = Image.new("RGB", (55, 58), "white")
    small.paste(make_icon(48), (4, 5), make_icon(48))
    small.save(out / "wizard-small.bmp")
    large = Image.new("RGB", (164, 314))
    d = ImageDraw.Draw(large)
    for y in range(314):  # degradê azul
        t = y / 313
        d.line([(0, y), (163, y)], fill=(int(30 + 29 * t), int(64 + 66 * t), int(175 + 71 * t)))
    white = Image.new("RGBA", (96, 96), (255, 255, 255, 235))
    mask = make_icon(96)
    large.paste(white, (34, 109), mask)
    large.save(out / "wizard-large.bmp")
    print(f"Ícones gerados em {out.resolve()}")
