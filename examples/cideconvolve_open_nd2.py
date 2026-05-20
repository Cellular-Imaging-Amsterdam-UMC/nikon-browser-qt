"""Helper for opening a Nikon ND2 image from an external application."""

from nikon_browser_qt import NikonBrowserDialog


def open_nd2_single(parent=None):
    ctx = NikonBrowserDialog.select_image_context(parent=parent)
    if ctx is None:
        return None
    handle = ctx.open()
    arr = handle.read_array()
    metadata = ctx.metadata
    return arr, metadata


def open_nd2_multiple(parent=None):
    contexts = NikonBrowserDialog.select_image_contexts(parent=parent)
    results = []
    for ctx in contexts:
        handle = ctx.open()
        results.append((handle.read_array(), ctx.metadata))
    return results
