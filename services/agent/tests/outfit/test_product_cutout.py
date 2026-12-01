from PIL import Image, ImageDraw

from app.outfit.product_cutout import cut_out_product
from app.outfit.providers.embedding import NoBackgroundRemover
from app.outfit.providers.loader import pixels


def test_cutout_removes_marketplace_frame_labels_and_background():
    image = Image.new("RGB", (280, 280), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 279, 279), outline="#202991", width=10)
    draw.rectangle((20, 15, 79, 37), fill="#bf483a")
    draw.rectangle((19, 115, 58, 153), fill="#20272b")
    draw.polygon([(97, 65), (182, 65), (192, 224), (148, 231), (139, 154), (131, 224), (88, 225)], fill="#075a82")

    garment = cut_out_product(image, NoBackgroundRemover())

    assert garment is not None
    assert garment.size == (105, 167)
    assert garment.getpixel((0, 0))[3] == 0
    assert garment.getpixel((51, 140))[3] == 0  # Khoảng trống giữa hai ống quần.
    assert garment.getpixel((45, 35)) == (7, 90, 130, 255)
    assert all(pixel[:3] == (7, 90, 130) for pixel in pixels(garment) if pixel[3] == 255)


def test_cutout_preserves_existing_alpha_and_avoids_guessing_on_busy_background():
    garment = Image.new("RGBA", (80, 80))
    ImageDraw.Draw(garment).ellipse((20, 15, 59, 64), fill="white")
    trimmed = cut_out_product(garment, NoBackgroundRemover())
    assert trimmed is not None
    assert trimmed.size == (40, 50)
    assert trimmed.getpixel((0, 0))[3] == 0
    assert cut_out_product(Image.new("RGB", (80, 80), "blue"), NoBackgroundRemover()) is None


def test_cutout_trims_black_letterbox_and_floodfills_studio_backdrop():
    # Simulate a marketplace photo with top/bottom black letterbox bars + warm beige studio backdrop
    image = Image.new("RGB", (300, 360), (236, 232, 224))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 299, 34), fill=(0, 0, 0))
    draw.rectangle((0, 325, 299, 359), fill=(0, 0, 0))
    # Garment touching near the bottom inside the beige backdrop
    draw.rectangle((95, 70, 205, 310), fill=(38, 62, 96))

    cutout = cut_out_product(image, NoBackgroundRemover())
    assert cutout is not None
    # Both black letterbox bars and beige studio backdrop were stripped, leaving just the ~111x241 garment
    assert cutout.width <= 120 and cutout.height <= 250
    # Center garment stays opaque
    cx, cy = cutout.width // 2, cutout.height // 2
    assert cutout.getpixel((cx, cy))[3] >= 240
    # Tiny low-res RGB thumbnail (< 120px) is rejected
    assert cut_out_product(Image.new("RGB", (90, 90), "white"), NoBackgroundRemover()) is None
