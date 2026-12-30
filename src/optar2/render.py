import zlib

from PIL import Image
from PIL.PdfParser import PdfDict, PdfName, PdfParser


def write_pdf(paths, output, sheet):
    w, h = (mm * 72 / 25.4 for mm in sheet.paper_mm)
    with output.open("x+b") as out:
        pdf = PdfParser(f=out, mode="w+b")
        pdf.start_writing()
        pdf.write_header()
        for _ in paths:
            pdf.pages.append(pdf.next_object_id(0))
        pdf.write_catalog()
        for page, path in zip(pdf.pages, paths):
            with Image.open(path) as im:
                if im.mode not in ("L", "RGB") or im.size != (
                    sheet.width_dots,
                    sheet.height_dots,
                ):
                    raise ValueError("Image does not match sheet geometry")
                img = pdf.write_obj(
                    None,
                    Type=PdfName("XObject"),
                    Subtype=PdfName("Image"),
                    Width=im.width,
                    Height=im.height,
                    ColorSpace=PdfName("DeviceGray" if im.mode == "L" else "DeviceRGB"),
                    BitsPerComponent=8,
                    Filter=PdfName("FlateDecode"),
                    stream=zlib.compress(im.tobytes(), 4),
                )
            content = pdf.write_obj(
                None, stream=b"q %f 0 0 %f 0 0 cm /sheet Do Q\n" % (w, h)
            )
            pdf.write_page(
                page,
                Resources=PdfDict(XObject=PdfDict(sheet=img)),
                MediaBox=[0, 0, w, h],
                Contents=content,
            )
        pdf.write_xref_and_trailer()
        pdf.close()
