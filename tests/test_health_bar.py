"""27/12: a barra laranja do Druida ficava presa em ~96% por causa da moldura dourada na ponta."""
import colorsys
import unittest
from PIL import Image, ImageDraw
from prototype.vision import Region, bar_fraction

# Calibração real da vida do usuário (Preparar): caixa 133 x 23, laranja da classe Druida.
HEALTH = Region(box=[0, 0, 133, 23], kind='color', hue=0.0776, saturation=0.9597, value=0.6284,
                threshold=0.94, baseline=0.6522)


def rgb(h, s, v):
    return tuple(int(c*255) for c in colorsys.hsv_to_rgb(h, s, v))


def frame(fill, border=True, text=False):
    image = Image.new('RGB', (133, 23), (20, 18, 15))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 3, 133, 19], fill=(30, 26, 20))                       # fundo vazio
    if fill > 0:
        draw.rectangle([0, 3, int(126*fill)-1, 19], fill=rgb(.0776, .96, .63))
    if border:                                                                # moldura dourada à direita
        draw.rectangle([127, 0, 132, 22], fill=rgb(.11, .7, .8))
        draw.rectangle([0, 0, 132, 2], fill=rgb(.11, .7, .8))
    if text:                                                                  # números brancos por cima
        for x in range(40, 80, 6):
            draw.rectangle([x, 7, x+2, 15], fill=(245, 245, 245))
    return image


class HealthBarTests(unittest.TestCase):
    def read(self, image):
        value, confidence = bar_fraction(image, HEALTH)
        return value if confidence >= .65 and value > .01 else None

    def test_partial_health_is_read_not_stuck_at_the_border(self):
        for fill in (.95, .8, .6, .3, .1):
            value = self.read(frame(fill))
            self.assertIsNotNone(value, fill)
            self.assertAlmostEqual(value, fill, delta=.03)

    def test_full_health_reads_full(self):
        self.assertEqual(self.read(frame(1.0)), 1.0)

    def test_without_border_it_still_reads(self):
        self.assertAlmostEqual(self.read(frame(.5, border=False)), 126*.5/133, delta=.03)

    def test_text_over_the_bar_does_not_break_it(self):
        self.assertAlmostEqual(self.read(frame(.8, text=True)), .8, delta=.03)

    def test_empty_bar_is_not_read_as_full(self):
        self.assertIsNone(self.read(frame(0)))


if __name__ == '__main__':
    unittest.main()
