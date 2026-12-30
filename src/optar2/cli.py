import argparse
from glob import glob
from pathlib import Path

from . import decode, encode
from .profiles import DEFAULT, PROFILES


def main():
    parser = argparse.ArgumentParser(
        prog="optar2", description="Print and recover optical archives"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    enc = sub.add_parser("encode", help="Render a file as a PDF or PNG")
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
    for command in (enc, dec):
        command.add_argument("--profile", choices=PROFILES, default=DEFAULT.name)
    args = parser.parse_args()
    try:
        if args.command == "encode":
            for path in encode(
                args.source,
                args.output,
                split=args.split,
                title=args.title,
                profile=args.profile,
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
                ],
                profile=args.profile,
            )
            path = args.output or Path(name)
            with path.open("xb") as f:
                f.write(data)
            print(f"Verified {len(data)} bytes: {path}")
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
