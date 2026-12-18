import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.partner_kit import build_own_extension, own_extension_files  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Build our own Outreach Chrome extension (with the LinkedIn reader) as a folder and a zip. "
                                            "People sign in with their normal Outreach account.")
    p.add_argument("--host", required=True, help="the server address, e.g. https://outreach.aivhub.com")
    p.add_argument("--out", default="outreach-extension", help="folder to write; a .zip of the same name is written beside it")
    a = p.parse_args()
    host = a.host.strip().rstrip("/")
    if not host.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        sys.exit("--host must start with https:// (or http://localhost for testing)")
    out = pathlib.Path(a.out).resolve()
    for name, data in own_extension_files(host=host).items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    out.with_suffix(".zip").write_bytes(build_own_extension(host=host))
    print(f"Folder: {out}\nZip:    {out.with_suffix('.zip')}")


if __name__ == "__main__":
    main()
