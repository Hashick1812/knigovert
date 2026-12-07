"""Рисует значок Читалки: раскрытая книга с закладкой. Запускается один раз, результат лежит в assets."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 512


def draw() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas = ImageDraw.Draw(image)
    canvas.rounded_rectangle((16, 16, SIZE - 16, SIZE - 16), radius=72, fill="#9c5b2e")
    # Две страницы раскрытой книги.
    canvas.polygon([(70, 140), (250, 170), (250, 420), (70, 390)], fill="#fbfaf7")
    canvas.polygon([(442, 140), (262, 170), (262, 420), (442, 390)], fill="#f1ebe0")
    for offset in range(0, 150, 36):
        canvas.line([(100, 200 + offset), (222, 220 + offset)], fill="#c9bfae", width=10)
        canvas.line([(290, 220 + offset), (412, 200 + offset)], fill="#c9bfae", width=10)
    # Закладка.
    canvas.polygon([(360, 120), (400, 120), (400, 230), (380, 210), (360, 230)], fill="#2b4a7d")
    return image


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "src" / "chitalka" / "assets" / "icon.ico"
    target.parent.mkdir(parents=True, exist_ok=True)
    draw().save(target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(target)
