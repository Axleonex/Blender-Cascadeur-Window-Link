import csc


def command_name():
    return "External commands.Temp Importer"


def run(scene):
    from .exchange import import_scene
    import_scene(scene)
