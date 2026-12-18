"""Cascadeur command. Sample on the scene thread, at most once per Blender request."""
import json
import time


def command_name():
    return "External commands.Live Sync"


def sample(scene, names, frame):
    model = scene.model_viewer()
    bv, dv = model.behaviour_viewer(), model.data_viewer()
    joints = {}
    for joint in bv.get_behaviours("Joint"):
        owner = bv.get_behaviour_owner(joint)
        name = model.get_object_name(owner)
        if name in names:
            if name in joints:
                raise ValueError("Multiple Cascadeur joints named " + name)
            joints[name] = bv.get_behaviour_by_name(owner, "Transform")
    if joints.keys() != names:
        raise ValueError("Missing Cascadeur joint: " + min(names - joints.keys()))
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


class Stream:
    """One outstanding request. Never wait for Blender inside an idle callback."""
    def __init__(self, client, events, names):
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
                    payload = json.dumps(sample(scene, self.names, frame), allow_nan=False).encode()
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
        names = set(request["bones"])
        if not 0 < len(names) <= 1024 or not all(isinstance(n, str) for n in names):
            raise ValueError("Live Sync requires 1–1024 named bones.")
        if not all(hasattr(events, name) for name in (
                "scene_idle_manager", "scene_activated_manager", "scene_before_removed_manager")):
            raise RuntimeError("This Cascadeur build does not support the required scene events.")
        client.send_message(sample(scene, names, request["frame"]))
        stream = Stream(client, events, names)
        stream.start()
    except Exception as exc:
        try:
            client.send_message({"error": str(exc)})
        finally:
            client.close()
