def resize_window(w, width, height):
    """Resize window via Browser.getWindowForTarget + Browser.setWindowBounds."""
    from mgd_chrome import resize
    return resize(w, width, height)