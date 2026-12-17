import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.partner_kit import build_own_extension, own_extension_files  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Build our own Outreach Chrome extension (with the LinkedIn reader) as a folder and a zip.")
    p.add_argument("--client-id", required=True, help="the publishable key, pk_...")
    p.add_argument("--host", required=True, help="the server address, e.g. https://app.example.com")
    p.add_argument("--out", default="outreach-extension", help="folder to write; a .zip of the same name is written beside it")
    a = p.parse_args()
    if not a.client_id.startswith("pk_"):
        sys.exit("--client-id must be a publishable key starting pk_")
    out = pathlib.Path(a.out).resolve()
    for name, data in own_extension_files(client_id=a.client_id, host=a.host).items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    out.with_suffix(".zip").write_bytes(build_own_extension(client_id=a.client_id, host=a.host))
    print(f"Folder: {out}\nZip:    {out.with_suffix('.zip')}")


if __name__ == "__main__":
    main()
