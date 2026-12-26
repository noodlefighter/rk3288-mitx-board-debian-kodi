"""Start the configured Kodi screensaver when the SD card has photos."""

import json
import os
from pathlib import Path

import xbmc
import xbmcaddon


PICTURES = Path("/run/kodi-runtime/pictures")
SLIDESHOW = "screensaver.picture.slideshow"
MODE = "screensaver.mode"
# Keep the startup check in step with Picture Slideshow Screensaver's image filter.
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".pcx", ".bmp",
               ".tga", ".ico", ".nef", ".webp", ".jp2", ".apng"}
DECODER_TYPES = {
    "heif": {".heic", ".heif"},
    "mpo": {".mpo"},
    "raw": {".3fr", ".arw", ".cr2", ".crw", ".dcr", ".dng", ".erf", ".kdc",
            ".mdc", ".mef", ".mos", ".mrw", ".nrw", ".orf", ".pef", ".ppm",
            ".raf", ".raw", ".rw2", ".srw", ".x3f"},
}


def setting(method, **params):
    response = json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": f"Settings.{method}", "params": params,
    })))
    if "error" in response:
        xbmc.log(f"RK3288 slideshow: {method}: {response['error']}", xbmc.LOGWARNING)
    return response.get("result")


def has_pictures(recursive):
    extensions = IMAGE_TYPES.copy()
    for decoder, formats in DECODER_TYPES.items():
        if xbmc.getCondVisibility(f"System.HasAddon(imagedecoder.{decoder})"):
            extensions.update(formats)
    for folder, subfolders, filenames in os.walk(PICTURES):
        if not recursive:
            subfolders.clear()
        if any(Path(name).suffix.lower() in extensions and (Path(folder) / name).is_file()
               for name in filenames):
            return True
    return False


def main():
    mode = setting("GetSettingValue", setting=MODE)
    if mode is None:
        return
    current = mode["value"]
    available = xbmc.getCondVisibility(f"System.AddonIsEnabled({SLIDESHOW})")
    if available and PICTURES.is_dir() and has_pictures(xbmcaddon.Addon(SLIDESHOW).getSettingBool("recursive")):
        if current == SLIDESHOW or setting("SetSettingValue", setting=MODE, value=SLIDESHOW) is True:
            xbmc.log("RK3288 slideshow: starting picture screensaver", xbmc.LOGINFO)
            xbmc.executebuiltin("ActivateScreensaver")
    elif current == SLIDESHOW:
        setting("SetSettingValue", setting=MODE, value="screensaver.xbmc.builtin.dim")


if __name__ == "__main__":
    main()
