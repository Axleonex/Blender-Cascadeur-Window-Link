"""Test the ZIP in disposable Blender with a local stand-in for Cascadeur."""
import importlib
import json
from pathlib import Path
import runpy
import socket
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import addon_utils
import bpy

root = Path(__file__).resolve().parents[1]
work = tempfile.TemporaryDirectory()
folder = Path(work.name)
with zipfile.ZipFile(runpy.run_path(str(root / "tools/build_release.py"))["ARCHIVE"]) as z:
    z.extractall(work.name)
sys.path.insert(0, work.name)
addon = importlib.import_module("cascadeur_bridge")
from cascadeur_bridge.workspace import runtime, templates, sync
from cascadeur_bridge.utils import file_handling
from cascadeur_bridge.operators import fbx_transfer
from cascadeur_bridge import addon_info

templates.template_directory = lambda: folder / "template"
addon_utils.enable("cascadeur_bridge", default_set=True)
ctx = bpy.context
wm = ctx.window_manager
assert wm.cbb_sync_mode == "MANUAL"
prefs = runtime.preferences()
prefs.csc_exe_path = bpy.app.binary_path
if sys.platform == "win32":
    from cascadeur_bridge.utils.csc_handling import CascadeurHandler
    from cascadeur_bridge.utils import connector
    user_settings = folder / "settings.json"
    user_settings.write_text('{"ScriptsDir":"","Python":{"Path":["other"]}}')
    user_root = folder / "CascadeurBlenderLink" / "python"
    with patch.object(connector, "user_paths", return_value=(user_root, user_settings)):
        assert bpy.ops.cbb.install_required_files() == {"FINISHED"}
        assert bpy.ops.cbb.install_required_files() == {"FINISHED"}
        assert json.loads(user_settings.read_bytes())["Python"]["Path"] == ["other", user_root.as_posix()]
        handler = CascadeurHandler()
        handler.check_connector(ctx.scene.cbb_fbx_settings.cbb_port)
        with patch("subprocess.Popen") as run_command:
            handler.execute_csc_command("commands.cascadeur_bridge.temp_exporter")
            assert run_command.call_args.args[0][-1] == "cascadeur_bridge.temp_exporter"
    assert addon.bl_info["doc_url"].endswith("/Blender-Cascadeur-Window-Link/blob/main/docs/USER-MANUAL.md")
    assert addon.bl_info["tracker_url"].endswith("/Blender-Cascadeur-Window-Link/issues")
prefs.csc_commands_path = str(folder / "commands")
with socket.socket() as port:
    port.bind(("127.0.0.1", 0))
    ctx.scene.cbb_fbx_settings.cbb_port = port.getsockname()[1]
assert bpy.ops.cbb.install_required_files() == {"FINISHED"}
assert (folder / "commands/cascadeur_bridge/live_sync.py").is_file()
bpy.ops.object.armature_add()
rig = ctx.active_object
rig.pose.bones[0].name = "root"
bpy.ops.object.mode_set(mode="EDIT")
child = rig.data.edit_bones.new("child")
child.head, child.tail = (0, 0, 1), (0, 0, 2)
child.parent = rig.data.edit_bones["root"]
bpy.ops.object.mode_set(mode="OBJECT")
rig.pose.bones["root"].keyframe_insert("location", frame=1)
rig.pose.bones["root"].location.x = 0.3
rig.pose.bones["root"].keyframe_insert("location", frame=5)
ctx.scene.frame_set(1)
original = rig.animation_data.action
calls, peers = [], []


def launch(self, name):
    calls.append(name)
    peers.append(socket.create_connection(("127.0.0.1", ctx.scene.cbb_fbx_settings.cbb_port), 1))


def send(peer, data):
    body = json.dumps(data).encode()
    peer.sendall(str(len(body)).encode().ljust(64) + body)


sync.CascadeurHandler.execute_csc_command = launch
session = sync.WorkspaceSync()
runtime.SESSION = SimpleNamespace(sync=session, window_pointer=ctx.window.as_pointer(), close=lambda: None)
session.tick(ctx, True)
session.tick(ctx, False)
assert not calls
wm.cbb_sync_mode = "AUTO"
session.tick(ctx, True)
session.suppress_return()
session.tick(ctx, False)
assert not calls
session.tick(ctx, True)
rig.select_set(False)
session.tick(ctx, False)
assert not calls and wm.cbb_sync_mode == "MANUAL"
rig.select_set(True)
wm.cbb_sync_mode = "AUTO"
session.tick(ctx, True)
session.tick(ctx, False)
session.tick(ctx, False)
assert calls == ["commands.cascadeur_bridge.temp_exporter"], (calls, addon_info.transfer_status)
op = next(iter(fbx_transfer._active.values()))
assert op.auto_return and not op.batch_export and not op.show_camera_after
path = file_handling.get_export_path()
ctx.scene.frame_end = 5
ctx.scene.cbb_fbx_settings.cbb_export_use_selection = True
ctx.scene.cbb_fbx_settings.cbb_import_ignore_leaf_bones = False
ctx.scene.cbb_fbx_settings.cbb_export_use_all_actions = False
ctx.scene.cbb_fbx_settings.cbb_export_use_nla_strips = False
fbx_transfer.export_fbx(path)
op.server_socket.run()
peers[-1].recv(4096)
send(peers[-1], [path])
for _ in range(10):
    if op.poll_transfer() is None:
        break
assert addon_info.transfer_status == "Transfer finished", addon_info.transfer_status
assert original.use_fake_user and rig.animation_data.action != original
peers[-1].close()
action = rig.animation_data.action
count = len(bpy.data.actions)
ctx.scene.frame_set(2)
ctx.view_layer.update()
expected = rig.pose.bones["root"].matrix_basis.copy()
ctx.scene.frame_set(1)
wm.cbb_sync_mode = "LIVE"
session.tick(ctx, True)
assert calls[-1].endswith("live_sync"), addon_info.transfer_status
peer = peers[-1]
assert b'"bones"' in peer.recv(4096)
rotation = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
reply = {"frame": 2, "pose": {"root": [[100, 0, 0], rotation], "child": [[100, 100, 0], rotation]}}
send(peer, reply)
session.tick(ctx, False)
ctx.view_layer.update()
assert ctx.scene.frame_current == 2 and session.live, addon_info.transfer_status
assert abs(rig.pose.bones["root"].matrix.translation.x - 1) < 0.0001
assert abs(rig.pose.bones["child"].matrix.translation.z - 1) < 0.0001
assert b"null" in peer.recv(4096)
ctx.scene.frame_set(4)
assert rig.pose.bones["child"].matrix_basis.is_identity
ctx.scene.frame_set(2)
wm.cbb_timeline_source = "BLENDER"
wm.cbb_frame_offset = 1
send(peer, reply)
session.tick(ctx, False)
assert peer.recv(4096)[64:] == b"1"
send(peer, {"frame": 1, "pose": reply["pose"]})
session.tick(ctx, False)
assert session.live.saved
sync.before_save(None)
assert wm.cbb_sync_mode == "MANUAL" and not session.live
assert rig.pose.bones["root"].matrix_basis == expected
assert rig.animation_data.action == action and len(bpy.data.actions) == count
wm.cbb_sync_mode = "LIVE"
session.tick(ctx, True)
assert session.live, addon_info.transfer_status
peer.close()
peers[-1].recv(4096)
send(peers[-1], {"frame": 1, "pose": {}})
session.tick(ctx, True)
assert not session.live and wm.cbb_sync_mode == "MANUAL"
assert "does not match" in addon_info.transfer_status
peers[-1].close()
# Reject moving rig space before a seek or pose overwrite.
parent = bpy.data.objects.new("Moving", None)
ctx.scene.collection.objects.link(parent)
rig.parent = parent
parent.keyframe_insert("location", frame=1)
parent.location.x = 1
parent.keyframe_insert("location", frame=3)
wm.cbb_sync_mode = "LIVE"
session.tick(ctx, True)
assert not session.live and "fixed armature" in addon_info.transfer_status, addon_info.transfer_status
rig.parent = None
parent_action = parent.animation_data.action
bpy.data.objects.remove(parent, do_unlink=True)
bpy.data.actions.remove(parent_action)
constraint = rig.pose.bones["root"].constraints.new("COPY_LOCATION")
wm.cbb_sync_mode = "LIVE"
session.tick(ctx, True)
assert not session.live and "unconstrained" in addon_info.transfer_status
rig.pose.bones["root"].constraints.remove(constraint)

def connected():
    wm.cbb_sync_mode = "LIVE"
    session.tick(ctx, True)
    assert session.live, addon_info.transfer_status
    peer = peers[-1]
    peer.recv(4096)
    send(peer, packet)
    session.tick(ctx, True)
    assert session.live, addon_info.transfer_status
    peer.recv(4096)
    return peer

packet = dict(reply, session="stable", length=30, frame=1,
              fps=ctx.scene.render.fps / ctx.scene.render.fps_base)
peer = connected()
session.control(ctx, "RECORD")
send(peer, packet)
session.tick(ctx, True)
sync.before_save(None)
session.tick(ctx, True)
assert session.live.paused and session.live.capture.count == 1
with patch.object(session.live.capture, "commit", side_effect=ValueError("retry")):
    try:
        session.control(ctx, "SAVE")
    except ValueError as exc:
        assert str(exc) == "retry"
    else:
        raise AssertionError("Expected failed save")
assert session.live.paused and session.live.capture.count == 1
session.control(ctx, "DISCARD")
peer.close()
assert rig.animation_data.action == action and len(bpy.data.actions) == count

# Reject incomplete and reordered ranges with no publication.
for frames in ([0, 2], [0, 1, 1], [2, 1, 0]):
    peer = connected()
    wm.cbb_bake_start, wm.cbb_bake_end = 0, 2
    session.control(ctx, "BAKE")
    send(peer, packet)
    session.tick(ctx, True)
    peer.recv(4096)
    send(peer, dict(packet, samples=[dict(packet, frame=i) for i in frames]))
    session.tick(ctx, True)
    assert not session.live and "out-of-order" in addon_info.transfer_status
    assert rig.animation_data.action == action and len(bpy.data.actions) == count
    peer.close()

peer = connected()
live = session.live
peer.close()
session.tick(ctx, True)
assert live.retries == 1
for attempt in (2, 3, 4):
    live.retry_at = 0
    with patch.object(live, "connect", side_effect=OSError("busy")):
        session.tick(ctx, True)
    if attempt < 4:
        assert live.retries == attempt and session.live
assert not session.live and wm.cbb_sync_mode == "MANUAL"
# A dropped Pull must leave the previous action intact and never replay.
objects, takes_before, requests = set(bpy.data.objects), len(rig.cbb_takes), len(calls)
for retry in (False, True):
    assert bpy.ops.cbb.import_cascadeur_action(
        "EXEC_DEFAULT", auto_return=False, batch_export=False, show_camera_after=False) == {"RUNNING_MODAL"}
    op = next(iter(fbx_transfer._active.values()))
    op.server_socket.run()
    peer = peers[-1]
    peer.recv(4096)
    if retry:
        path = file_handling.get_export_path()
        fbx_transfer.export_fbx(path)
        send(peer, [path])
    else:
        peer.close()
    for _ in range(10):
        if op.poll_transfer() is None:
            break
    peer.close()
    assert addon_info.operation_completed and set(bpy.data.objects) == objects
    assert len(calls) == requests + 1 + int(retry)
    assert len(rig.cbb_takes) == takes_before + int(retry), addon_info.transfer_status
    assert (rig.animation_data.action != action) == retry
runtime.SESSION = None
addon_utils.disable("cascadeur_bridge", default_set=True)
assert not hasattr(wm, "cbb_sync_mode") and sync.before_save not in bpy.app.handlers.save_pre
print("CBB_SYNC_PASS", bpy.app.version_string)
work.cleanup()
