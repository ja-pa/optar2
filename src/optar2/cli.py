import argparse
from pathlib import Path
from glob import glob
from . import encode, decode


def main():
    parser = argparse.ArgumentParser(
        prog="optar2", description="Print and recover FF3-64X archives"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    enc = sub.add_parser("encode", help="Render a file as an A4 PDF or PNG")
    enc.add_argument("source")
    enc.add_argument("-o", "--output", required=True)
    enc.add_argument(
        "--title",
        help="Print a short label on each sheet (1-32 printable ASCII characters)",
    )
    enc.add_argument(
        "--split", action="store_true", help="Allow multiple numbered PDFs"
    )
    dec = sub.add_parser("decode", help="Recover a file from scans or photographs")
    dec.add_argument("images", nargs="+")
    dec.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "encode":
            for path in encode(
                args.source, args.output, split=args.split, title=args.title
            ):
                print(path)
        else:
            name, data = decode(
                [
                    p
                    for arg in args.images
                    for p in (
                        [arg] if Path(arg).is_file() else sorted(glob(arg)) or [arg]
                    )
                ]
            )
            path = args.output or Path(name)
            with path.open("xb") as f:
                f.write(data)
            print(f"Verified {len(data)} bytes: {path}")
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
