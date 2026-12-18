import csc


def command_name():
    return "External commands.Temp Exporter"


def run(scene):
    from .exchange import export_scenes
    export_scenes(scene, batch=False)
