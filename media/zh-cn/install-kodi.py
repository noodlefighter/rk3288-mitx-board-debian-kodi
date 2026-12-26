#!/usr/bin/env python3
"""Install the locked Chinese resources and register preinstalled Kodi add-ons."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from urllib.request import urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
NATIVE_SOURCES = HERE.parent / "native-kodi"


def download(record, cache):
    name = f'{record["id"]}-{record["version"]}.zip'
    archive = cache / name
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            temp = Path(directory) / name
            url = record["url"]
            urls = [url]
            if url.startswith("https://mirrors.kodi.tv/addons/"):
                urls.append(url.replace("https://mirrors.kodi.tv/addons/",
                                        "https://mirrors.sau.edu.cn/kodi/addons/"))
            errors = []
            for source in urls:
                try:
                    with urlopen(source, timeout=45) as response, temp.open("wb") as output:
                        shutil.copyfileobj(response, output)
                    break
                except OSError as error:
                    errors.append(f"{source}: {error}")
            else:
                raise ValueError(f"Could not download {name}: {'; '.join(errors)}")
            verify_sha256(temp, record["sha256"])
            temp.replace(archive)
    else:
        verify_sha256(archive, record["sha256"])
    return archive


def verify_sha256(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {path}")


def write_xml(path, tree):
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(tree)
    ET.ElementTree(tree).write(path, encoding="utf-8", xml_declaration=True)


def install_addon(record, cache, addons):
    addon_id = record["id"]
    with ZipFile(download(record, cache)) as archive:
        # Validate the entire archive before extracting any files.
        for entry in archive.infolist():
            name = Path(entry.filename)
            if (name.is_absolute() or ".." in name.parts or
                    not name.parts or name.parts[0] != addon_id or
                    stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError(f"Unexpected ZIP member {entry.filename}")
        info = ET.fromstring(archive.read(f"{addon_id}/addon.xml"))
        if (info.get("id"), info.get("version")) != (addon_id, record["version"]):
            raise ValueError(f"Unexpected add-on metadata for {addon_id}")
        archive.extractall(addons)


def configure_picture_slideshow(addons, profile):
    screensaver = addons / "screensaver.picture.slideshow"
    settings = profile / "addon_data/screensaver.picture.slideshow/settings.xml"
    if not settings.exists():
        tree = ET.Element("settings", version="2")
        for name, value in {"type": "2", "path": "/run/kodi-runtime/pictures/",
                            "effect": "1", "random": "false"}.items():
            ET.SubElement(tree, "setting", id=name).text = value
        write_xml(settings, tree)

    # Refresh the file list at launch so edits to the SD card are visible after a reboot.
    gui = screensaver / "lib/gui.py"
    source = gui.read_text(encoding="utf-8")
    old = "        self._get_items()\n"
    if source.count(old) != 1:
        raise ValueError("Update the Kodi picture slideshow cache refresh for this add-on version")
    gui.write_text(source.replace(old, "        self._get_items(update=True)\n"), encoding="utf-8")

    service = "service.rk3288.pictures"
    shutil.copytree(NATIVE_SOURCES / service, addons / service, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    return service


def configure_kodi(stage, profile, cache):
    debian = stage / "usr/share/kodi"
    native = profile == "native"
    if native:
        bundle = stage / "opt/rk3288-native-kodi"
        kodi = bundle / "overlay/usr/share/kodi"
        settings = bundle / "storage/.kodi/userdata/guisettings.xml"
        system = bundle / "SYSTEM"

        def read_original(path):
            return subprocess.check_output(["unsquashfs", "-cat", str(system),
                                            f"usr/share/kodi/{path}"])

        # LibreELEC's Arial font set uses DejaVu. Debian Kodi provides Droid Sans
        # Fallback with the required CJK glyphs under the same filename.
        font = kodi / "media/Fonts/arial.ttf"
        font.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(debian / "media/Fonts/arial.ttf", font)
        notices = bundle / "overlay/usr/share/doc/rk3288-kodi-fonts"
        notices.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stage / "usr/share/doc/kodi-data/copyright", notices / "copyright")
    else:
        kodi = debian
        settings = stage / "home/desktop/.kodi/userdata/guisettings.xml"

        def read_original(path):
            return (kodi / path).read_bytes()

    addons = kodi / "addons"
    records = [record for record in json.loads((HERE / "addons.lock.json").read_text())
               if profile in record["profiles"]]
    if not records:
        raise ValueError(f"Empty add-on lock for {profile}")
    for record in records:
        install_addon(record, cache, addons)

    # Kodi creates its own Addons database. Optional system add-ons start
    # enabled on a new profile and may still be disabled by the user.
    manifest = "system/addon-manifest.xml"
    tree = ET.fromstring(read_original(manifest))
    extra = {record["id"] for record in records}
    if native:
        extra.add(configure_picture_slideshow(addons, settings.parent))
    else:
        extra.update(path.parent.name for path in addons.glob("game.libretro*/addon.xml"))
        extra.add("peripheral.joystick")
    for addon_id in sorted(extra - {node.text for node in tree.findall("addon")}):
        ET.SubElement(tree, "addon", {"optional": "true"}).text = addon_id
    write_xml(kodi / manifest, tree)

    for addon_id in ("metadata.themoviedb.org.python", "metadata.tvshows.themoviedb.org.python"):
        path = f"addons/{addon_id}/resources/settings.xml"
        tree = ET.fromstring(read_original(path))
        language_id = ("languageDetails" if native and addon_id.startswith("metadata.tvshows.")
                       else "language")
        language = tree.find(f".//setting[@id='{language_id}']")
        if language is None:
            raise ValueError(f"Missing {addon_id} language setting")
        default = language.find("default")
        if default is None:
            language.set("default", "zh-CN")
        else:
            default.text = "zh-CN"
        write_xml(kodi / path, tree)

    tree = ET.parse(settings).getroot() if settings.exists() else ET.Element("settings", version="2")
    for key, value in {"locale.language": "resource.language.zh_cn",
                       "locale.country": "Beijing (24h)",
                       "locale.keyboardlayouts": "English QWERTY|Chinese BasePY",
                       "lookandfeel.font": "Arial"}.items():
        node = tree.find(f"setting[@id='{key}']")
        if node is None:
            node = ET.SubElement(tree, "setting", id=key)
        node.attrib.pop("default", None)
        node.text = value
    write_xml(settings, tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("profile", choices=("desktop", "native"))
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    configure_kodi(args.stage, args.profile, args.cache)


if __name__ == "__main__":
    main()
