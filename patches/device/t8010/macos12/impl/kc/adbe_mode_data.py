"""Build ADBE mode data without reading or patching a kernel.

Only the requested J71 portrait geometry is fixed here. Caller-supplied mode
IDs and encoded sync rates must be verified for the target panel separately.
This module does not register a Refract patch.
"""

J71_ACTIVE_PIXELS = (1536, 2048)


def j71_mode_elements(*, timing_id, color_id, horizontal_rate_q16, vertical_rate_q16):
    """Return an isolated TimingElements / ColorElements plist fragment as a dict."""
    for name, value, minimum, maximum in (
        ("timing_id", timing_id, 1, 0xFFFFFFFF),
        ("color_id", color_id, 1, 0xFFFFFFFE),
        ("horizontal_rate_q16", horizontal_rate_q16, 1, 0xFFFFFFFF),
        ("vertical_rate_q16", vertical_rate_q16, 1, 0xFFFFFFFF),
    ):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{name} must be an integer in {minimum}..{maximum}")

    def axis(active, rate_q16):
        return {
            "Active": active,
            "PreciseSyncRate": rate_q16,
            "SyncRate": rate_q16,
            "PixelRepetition": 0,
        }

    def color(ident, score):
        return {
            "ID": ident, "ElementType": 1, "PixelEncoding": 0, "Depth": 8,
            "Colorimetry": 16, "EOTF": 0, "DynamicRange": 0,
            "IsVirtual": False, "Score": score,
        }

    width, height = J71_ACTIVE_PIXELS
    return {
        "TimingElements": [{
            "ID": timing_id,
            "ElementType": 0,
            "HorizontalAttributes": axis(width, horizontal_rate_q16),
            "VerticalAttributes": axis(height, vertical_rate_q16),
            "IsVirtual": False,
            "IsPreferred": True,
            "IsOverscanned": False,
            "Score": 1000,
        }],
        "ColorElements": [color(color_id, 2), color(color_id + 1, 1)],
    }
