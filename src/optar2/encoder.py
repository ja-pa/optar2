from pathlib import Path
from tempfile import TemporaryDirectory

from .format import pages
from .layout import Layout
from .profiles import DEFAULT
from .render import write_pdf


def encode(source, output, *, split=False, title=None, profile=DEFAULT):
    """Write a PNG/PDF or numbered PDFs. The optional title is printed only."""
    if title is not None:
        if not (
            title.isascii()
            and title.isprintable()
            and title.strip()
            and len(title) <= 32
        ):
            raise ValueError(
                "Title must contain 1-32 printable ASCII characters and cannot be blank"
            )
        title = title.strip()
    source, out = Path(source), Path(output)
    ext = out.suffix.lower()
    if ext not in (".png", ".pdf") or (split and ext != ".pdf"):
        raise ValueError("Use .pdf for --split, otherwise .png or .pdf")
    layout = Layout(profile)
    sheet = layout.spec.sheet
    files = []
    for i, n, raw in pages(
        source.read_bytes(), source.name, split, profile=layout.spec
    ):
        if i == 1:
            files = (
                [out]
                if n == 1
                else [out.with_name(f"{out.stem}-{j:03}.pdf") for j in range(1, n + 1)]
            )
            for path in files:
                if path.exists():
                    raise FileExistsError(f"Already exists: {path}")
        image = layout.sheet(raw, f"{i} / {n}", title=title)
        path = files[i - 1]
        if ext == ".png":
            with path.open("xb") as f:
                image.save(f, format="PNG", dpi=(sheet.dpi, sheet.dpi))
        else:
            with TemporaryDirectory() as work:
                tmp = Path(work) / "sheet.png"
                image.save(tmp, compress_level=1)
                write_pdf([tmp], path, sheet)
    return files
