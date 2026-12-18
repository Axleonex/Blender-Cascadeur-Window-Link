"""Coordinate conversion, independent of Blender and the desktop APIs."""


def viewport_rectangle(region, occluders, window_size, client_rect):
    """Return a screen rectangle for a Blender WINDOW region, or None.

    Blender reports bottom-left coordinates; Win32 uses top-left coordinates.
    Floating sidebars can overlap the WINDOW region, so trim their edge strips.
    Scale against the actual client size rather than assuming a monitor's DPI.
    All rectangles are (x, y, width, height).
    """
    x, y, width, height = region
    right, top = x + width, y + height
    for ox, oy, ow, oh in occluders:
        if ow <= 1 or oh <= 1 or oy >= top or oy + oh <= y:
            continue
        if ox <= x + 2 and ox + ow >= right - 2:
            if oy + oh >= top - 2:
                top = max(y, oy)
            elif oy <= y + 2:
                y = min(top, oy + oh)
        elif ox <= x + 2 and ox + ow > x:
            x = min(right, ox + ow)
        elif ox < right and ox + ow >= right - 2:
            right = max(x, ox)
    ww, wh = window_size
    cx, cy, cw, ch = client_rect
    if ww <= 0 or wh <= 0 or cw <= 0 or ch <= 0:
        return None
    # Keep an inset so the editor's resize borders remain clickable.
    left = max(0, x + 2)
    bottom = max(0, y + 2)
    right = min(ww, right - 2)
    top = min(wh, top - 2)
    if right - left < 160 or top - bottom < 120:
        return None
    sx, sy = cw / ww, ch / wh
    return (round(cx + left * sx), round(cy + (wh - top) * sy),
            round((right - left) * sx), round((top - bottom) * sy))
