from dataclasses import asdict
from pathlib import Path
import json
import tempfile
import unittest
from PIL import Image, ImageDraw
from prototype.telemetry import FIELDS, read_packet, TelemetryReader
from prototype.strip import crc24, decode_v2, diagnostic_crop, PILOT
from tests.test_automatic import packet, encoded


def render(packet_value=None):
    p=packet_value or packet()
    data={'magic':0x535446,'version':2,**asdict(p)}
    values=[data[name] for name in FIELDS[:-1]]
    values.append(crc24(values))
    image=Image.new('RGB',(216,18))
    draw=ImageDraw.Draw(image)
    def paint(col,row,color): draw.rectangle((col*6,row*6,col*6+5,row*6+5),fill=color)
    for col in range(36):
        level=(255 if col%2==0 else 0) if col<4 else (col-4)*17 if col<20 else 255*((PILOT>>(35-col))&1)
        paint(col,0,(level,level,level))
    halves=[]
    for value in values: halves.extend([value>>12,value&4095])
    for i,value in enumerate(halves):
        paint(i%36,1+i//36,(((value>>8)&15)*17,((value>>4)&15)*17,(value&15)*17))
    return image


class StripTests(unittest.TestCase):
    def test_crc_standard_vector(self):
        self.assertEqual(crc24([int.from_bytes(part,'big') for part in (b'123',b'456',b'789')]),0x21CF02)

    def test_roundtrip_v2(self):
        p=packet(token=0xDBCAFF,heartbeat=65535,skin_seq=18)
        result=read_packet(render(p))
        self.assertEqual(result,p)
        self.assertEqual(result.protocol,2)

    def test_previous_one_line_selection_upgrades_without_recalibrating_bars(self):
        result=read_packet(render(),(0,0,216,6))
        self.assertEqual(result,packet())
        self.assertEqual(result.protocol,2)

    def test_channel_rounding_tolerated(self):
        image=render().point(lambda value:max(0,min(255,value-1)))
        self.assertEqual(read_packet(image),packet())

    def test_color_curve_and_parent_alpha_measured_from_palette(self):
        image=render().point(lambda value:round((value/255)**1.2*220+5))
        self.assertEqual(read_packet(image),packet())

    def test_noise_in_single_center_pixel_is_rejected_by_median_not_packet(self):
        image=render()
        image.putpixel((3,9),(17,34,51))
        self.assertEqual(read_packet(image),packet())

    def test_changed_whole_cell_fails_crc(self):
        image=render()
        ImageDraw.Draw(image).rectangle((0,6,5,11),fill=(0,0,0))
        with self.assertRaises(ValueError): read_packet(image)

    def test_displaced_and_scaled_strip_located(self):
        frame=Image.new('RGB',(800,300),(67,39,22))
        frame.paste(render().resize((270,22),Image.Resampling.NEAREST),(31,17))
        reader=TelemetryReader((0,0,216,6))
        self.assertEqual(reader.read(frame,0),packet())
        self.assertEqual(reader.protocol,2)
        self.assertIsNotNone(reader.box)
        self.assertEqual(reader.read(frame,.2),packet())

    def test_invalid_saved_box_does_not_block_valid_default(self):
        reader=TelemetryReader((999,999,1200,1200))
        self.assertEqual(reader.read(render(),0),packet())

    def test_unrelated_gradient_is_not_accepted(self):
        image=Image.new('RGB',(250,25))
        draw=ImageDraw.Draw(image)
        for x in range(250): draw.line((x,0,x,24),fill=(x,x,x))
        with self.assertRaises(ValueError): TelemetryReader().read(image,0)

    def test_legacy_valid_still_supported(self):
        result=TelemetryReader().read(encoded(packet()),0)
        self.assertEqual(result,packet())
        self.assertEqual(result.protocol,1)

    def test_legacy_bad_checksum_requests_addon_update(self):
        image=encoded(packet())
        image.putpixel((15,3),(1,2,3))
        with self.assertRaisesRegex(ValueError,'antiga detectada'):
            TelemetryReader().read(image,0)

    def test_diagnostic_saves_only_top_crop_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            image=Image.new('RGB',(1600,900))
            path=diagnostic_crop(image,tmp,'test',box=(0,0,216,6))
            with Image.open(path) as crop: self.assertEqual(crop.size,(900,180))
            report=json.loads((Path(tmp)/'telemetry-diagnostic.json').read_text())
            self.assertEqual(report['capture_size'],[1600,900])
            self.assertEqual(report['configured_box'],[0,0,216,6])


if __name__=='__main__': unittest.main()
