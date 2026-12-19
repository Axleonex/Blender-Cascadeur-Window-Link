"""Cascadeur command. Sample on the scene thread, at most once per Blender request."""
import json
import time
import uuid


def command_name():
    return "External commands.Live Sync"


def targets(scene, names):
    model = scene.model_viewer()
    bv, dv = model.behaviour_viewer(), model.data_viewer()
    joints, ids = {}, {}
    for joint in bv.get_behaviours("Joint"):
        owner = bv.get_behaviour_owner(joint)
        name = model.get_object_name(owner)
        if name in names:
            if name in joints:
                raise ValueError("Multiple Cascadeur joints named " + name)
            ids[name] = str(owner)
            joints[name] = bv.get_behaviour_by_name(owner, "Transform")
    if joints.keys() != names:
        raise ValueError("Missing Cascadeur joint: " + min(names - joints.keys()))
    return bv, dv, joints, ids


def sample(scene, names, frame, resolved=None):
    bv, dv, joints, _ = resolved or targets(scene, names)
    if frame is not None:
        if type(frame) is not int or not 0 <= frame < dv.get_animation_size():
            raise ValueError("Blender playhead is outside the Cascadeur animation.")
        if scene.get_current_frame() != frame:
            scene.set_current_frame(frame)
    frame = scene.get_current_frame()
    pose = {}
    for name, transform in joints.items():
        pos = dv.get_data_value(bv.get_behaviour_data(transform, "global_position"), frame)
        rot = dv.get_data_value(bv.get_behaviour_data(transform, "global_rotation"), frame)
        pose[name] = [[float(v) for v in pos], rot.to_rotation_matrix().tolist()]
    return {"frame": frame, "pose": pose}


# Cascadeur reloads Python command modules for each invocation. Its native
# module persists. Tie a random token to this exact scene wrapper, never a filename.
def _identity(scene, ids, *, create=True):
    try:
        import csc
        if not isinstance(csc, type(time)):
            raise ImportError
        store = csc.__dict__
    except ImportError:
        store = globals()  # offline protocol tests
    key = "_cascadeur_blender_link_scene"
    pair = store.get(key)
    if not pair or pair[0] is not scene or pair[2] != ids:
        # A rejected Pull Take must not discard the original pairing.
        if not create:
            return None
        pair = store[key] = (scene, uuid.uuid4().hex, ids)
    return pair[1]


def metadata(scene, ids):
    session = _identity(scene, ids)
    fps = None
    try:
        import csc
        view = csc.app.get_application().get_scene_manager().current_scene()
        if view.domain_scene() is scene:
            settings = view.get_setting_handler()
            fps = (float(settings.get_float_value("Scene", "Fps"))
                   * int(settings.get_int_value("Scene", "FpsFactor")))
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
        pass
    return {"session": session, "fps": fps,
            "length": scene.model_viewer().data_viewer().get_animation_size()}


def response(scene, names, frame, channels, resume):
    resolved = targets(scene, names)
    info = metadata(scene, resolved[3])
    if resume and info["session"] != resume:
        raise ValueError("Cascadeur scene changed. Confirm the target and restart Live Sync.")
    if isinstance(frame, list):
        if (len(frame) != 2 or not all(type(i) is int for i in frame)
                or not 0 <= frame[0] <= frame[1] < info["length"]
                or frame[1] - frame[0] >= 4):
            raise ValueError("Invalid bake range")
        # Bounded work per idle event. Every requested frame is read back.
        original = scene.get_current_frame()
        try:
            return dict(info, samples=[sample(scene, names, i, resolved)
                                       for i in range(frame[0], frame[1] + 1)])
        finally:
            if scene.get_current_frame() != original:
                scene.set_current_frame(original)
    result = sample(scene, names, frame, resolved)
    result.update(info)
    if channels:
        try:
            from . import scene_channels
            result["channels"] = scene_channels.sample(scene, result["frame"], channels)
        except Exception as exc:
            result["channels"] = {"error": str(exc)}
    return result


def handshake(scene, request):
    names = request["bones"]
    if (not isinstance(names, list) or not 0 < len(names) <= 1024
            or not all(isinstance(n, str) and n for n in names)
            or len(names) != len(set(names))):
        raise ValueError("Live Sync requires unique, named bones (1-1024).")
    return response(scene, set(names), request["frame"], request.get("channels"),
                    request.get("resume"))


class Stream:
    """One outstanding request. Never wait for Blender inside an idle callback."""
    def __init__(self, client, events, names, channels=None, session=None):
        self.channels = channels
        self.session = session
        self.client = client
        self.sock = client.client_socket
        self.sock.setblocking(False)
        self.events = events
        self.names = names
        self.incoming = bytearray()
        self.outgoing = bytearray()
        self.deadline = time.monotonic() + 15
        self.closed = False
        self.failed = False
        self.subscriptions = []

    def start(self):
        for manager, callback in ((self.events.scene_idle_manager, self.tick),
                                  (self.events.scene_activated_manager, self.stop),
                                  (self.events.scene_before_removed_manager, self.stop)):
            self.subscriptions.append((manager, manager.subscribe(callback)))

    def stop(self, *_):
        if self.closed:
            return
        self.closed = True
        self.client.close()
        # EventManager iterates its live callback dictionary during dispatch.
        for manager, index in self.subscriptions:
            self.events.scene_idle_manager.execute_when_idle(
                lambda m=manager, i=index: m.unsubscribe(i))

    def tick(self, scene):
        if self.closed:
            return
        if time.monotonic() > self.deadline:
            self.stop()
            return
        try:
            if not self.outgoing:
                data = self.sock.recv(256)
                if not data:
                    self.stop()
                    return
                self.incoming.extend(data)
                if len(self.incoming) < 64:
                    return
                size = int(self.incoming[:64])
                if not 0 < size <= 64:
                    raise ValueError("Invalid live request size")
                if len(self.incoming) < 64 + size:
                    return
                frame = json.loads(self.incoming[64:])
                self.incoming.clear()
                self.deadline = time.monotonic() + 15
                try:
                    payload = json.dumps(response(
                        scene, self.names, frame, self.channels, self.session),
                        allow_nan=False).encode()
                except Exception as exc:
                    self.failed = True
                    payload = json.dumps({"error": str(exc)}).encode()
                self.outgoing.extend(str(len(payload)).encode().ljust(64) + payload)
            sent = self.sock.send(self.outgoing)
            del self.outgoing[:sent]
            if not sent or (self.failed and not self.outgoing):
                self.stop()
        except BlockingIOError:
            return
        except (OSError, ValueError):
            self.stop()


def run(scene):
    from .client_socket import ClientSocket
    client = ClientSocket()
    try:
        import events
        request = client.receive_message()
        if not all(hasattr(events, name) for name in (
                "scene_idle_manager", "scene_activated_manager", "scene_before_removed_manager")):
            raise RuntimeError("This Cascadeur build does not support the required scene events.")
        initial = handshake(scene, request)
        client.send_message(initial)
        stream = Stream(client, events, set(request["bones"]), request.get("channels"),
                        initial["session"])
        stream.start()
    except Exception as exc:
        try:
            client.send_message({"error": str(exc)})
        finally:
            client.close()
