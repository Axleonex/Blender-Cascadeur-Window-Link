"""Exercise the host's legacy ZIP installer in a disposable factory profile."""
import argparse
from pathlib import Path
import sys

import addon_utils
import bpy

MODULE = "cascadeur_bridge"
OPERATORS = ("select_character", "check_character", "send_character", "pull_take")
ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "dist" / "Blender-Cascadeur-Window-Link-2.4.2.zip"

parser = argparse.ArgumentParser()
parser.add_argument("profile", type=Path)
parser.add_argument("upgrade", type=Path)
parser.add_argument("--fresh", action="store_true")
parser.add_argument("--preload", type=Path)
parser.add_argument("--overwrite", action="store_true")
parser.add_argument("--failed-install", type=Path)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
profile = args.profile.resolve()

# Refuse to run against the real profile. This test removes the test add-on.
scripts = Path(bpy.utils.user_resource("SCRIPTS")).resolve()
config = Path(bpy.utils.user_resource("CONFIG")).resolve()
assert bpy.app.background and scripts.is_relative_to(profile) and config.is_relative_to(profile)
assert MODULE not in sys.modules

def install(path):
    print("INSTALL", path.name, flush=True)
    result = bpy.ops.preferences.addon_install(filepath=str(path.resolve()), overwrite=True)
    assert result == {"FINISHED"}, result
    if not addon_utils.check(MODULE)[1]:
        assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}

if not args.fresh:
    install(args.preload or BASE)
    assert addon_utils.check(MODULE)[1]
    assert "cascadeur_bridge.operators.fbx_transfer" in sys.modules
    assert bpy.ops.preferences.addon_disable(module=MODULE) == {"FINISHED"}
    if not args.overwrite:
        area = bpy.context.window.screen.areas[0]
        with bpy.context.temp_override(area=area):
            assert bpy.ops.preferences.addon_remove(module=MODULE) == {"FINISHED"}
    assert "cascadeur_bridge.operators.fbx_transfer" in sys.modules, "Host did not retain the old submodule"

if args.failed_install:
    try:
        install(args.failed_install)
    except RuntimeError as exc:
        assert "CBB_OT_select_character" in str(exc), exc
        assert MODULE not in sys.modules
        assert "cascadeur_bridge.operators.fbx_transfer" in sys.modules
        print("REPRODUCED_CACHED_FBX_ERROR", flush=True)
    else:
        raise AssertionError("Expected the previous installer to fail during an in-session upgrade")

install(args.upgrade)
module = sys.modules[MODULE]
version = ".".join(map(str, module.bl_info["version"]))
assert args.upgrade.name.endswith("-" + version + ".zip"), version
assert addon_utils.check(MODULE)[1]
for name in OPERATORS:
    getattr(bpy.ops.cbb, name).get_rna_type()
assert hasattr(bpy.types.WindowManager, "cbb_show_takes")
assert bpy.ops.preferences.addon_disable(module=MODULE) == {"FINISHED"}
assert not hasattr(bpy.types.WindowManager, "cbb_show_takes")
assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
assert bpy.ops.preferences.addon_disable(module=MODULE) == {"FINISHED"}
print("BLENDCAS_INSTALL_PASS", bpy.app.version_string, version, flush=True)
