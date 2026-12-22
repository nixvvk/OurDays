"""Invented people for the checks that need a real face reader. Every face is drawn here: no photo of anybody is used."""
from PIL import Image, ImageDraw, ImageFilter

# Skin, hair, eyes, half of the width and height of the head, a beard, a fringe. The reader tells these two apart well.
BEN = (130, 85, 60), (20, 18, 18), (30, 20, 15), 92, 150, True, True
ANNA = (240, 205, 185), (190, 150, 80), (60, 100, 140), 118, 135, False, False


def person(skin, hair, eyes, wide, long, beard, fringe):
    """A drawn head and neck on a clear ground, 400 by 400 pixels, good enough for the face reader to take it for a face."""
    image = Image.new('RGBA', (400, 400), (*hair, 0))
    draw, dark = ImageDraw.Draw(image), tuple(value * 3 // 4 for value in skin)

    def oval(x, y, w, h, fill):
        draw.ellipse((x - w, y - h, x + w, y + h), fill=fill)
    draw.rectangle((150, 290, 250, 400), fill=dark)
    oval(200, 165, wide * 1.14, long, hair)
    oval(200, 200, wide, long, skin)
    if fringe:
        draw.pieslice((200 - wide * 1.05, 40, 200 + wide * 1.05, 210), 180, 360, fill=hair)
        oval(200, 190, wide * .9, long * .6, skin)
    if beard:
        draw.pieslice((200 - wide, 200 - long, 200 + wide, 200 + long), 15, 165, fill=hair)
        oval(200, 210, wide * .75, 65, skin)
    for side in (-1, 1):
        x = 200 + side * wide * .43
        oval(x, 185, wide * .3, 20, dark)
        oval(x, 185, wide * .21, 11, 'white')
        oval(x, 185, 11, 11, eyes)
        oval(x, 185, 5, 5, 'black')
        draw.line((x - wide * .27, 155, x + wide * .27, 155), fill=hair, width=9)
        oval(200 + side * 9, 247, 5, 4, (60, 30, 25))
    draw.polygon([(195, 185), (205, 185), (218, 243), (182, 243)], fill=dark)
    oval(200, 284, wide * .36, 12, (165, 70, 70))
    draw.line((200 - wide * .34, 284, 200 + wide * .34, 284), fill=(90, 30, 30), width=3)
    return image.filter(ImageFilter.GaussianBlur(2))
