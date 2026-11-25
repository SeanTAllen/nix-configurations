import argparse
import os
import tempfile
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Package an encrypted Brave export for installation on NixOS."
    )
    parser.add_argument("encrypted", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    with args.encrypted.open("rb") as payload:
        if payload.readline(24) != b"age-encryption.org/v1\n":
            parser.error("Expected an age-encrypted export")
        payload.seek(0)
        with tempfile.NamedTemporaryFile(dir=args.bundle.parent) as out:
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                bundle.write(base / "install.py", "__main__.py")
                for name in (
                    "schema.py",
                    "native_search.py",
                    "gui_job.py",
                    "settings-runtime.nix",
                ):
                    bundle.write(base / name, name)
                bundle.writestr("profiles.age", payload.read())
            out.flush()
            os.fsync(out.fileno())
            os.link(out.name, args.bundle)


if __name__ == "__main__":
    main()
