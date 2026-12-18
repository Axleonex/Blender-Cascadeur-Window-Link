import bpy
from .main_panel import PanelBasics


class CBB_PT_csc_bridge_info(PanelBasics, bpy.types.Panel):
    bl_idname = "CBB_PT_csc_bridge_info"
    bl_label = "Information"
    bl_parent_id = "CBB_PT_parent"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.label(text="", icon="INFO")

    def draw(self, context):
        layout = self.layout

        from .. import bl_info
        box = layout.box()
        box.label(text="Blender Cascadeur Porter")
        column = box.column()

        row = column.row(align=True)
        row.scale_y = 1.1
        row.operator("wm.url_open", text="Manual", icon="HELP").url = bl_info["doc_url"]
        row.operator("wm.url_open", text="Issues", icon="URL").url = bl_info["tracker_url"]
        column.operator("wm.url_open", text="GitHub", icon="SCRIPT").url = (
            bl_info["tracker_url"].rsplit("/", 1)[0])
