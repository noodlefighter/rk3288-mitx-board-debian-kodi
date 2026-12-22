"""Present packed RK3288 decoder buffers in the player's X11 drawing area."""
import ctypes
from threading import Lock
from time import monotonic

import gi

gi.require_version("GstAllocators", "1.0")
from gi.repository import GdkX11, GLib, Gst, GstAllocators, GstVideo

FULL_RANGE = getattr(GstVideo.VideoColorRange, "0_255")


class PackedDisplay:
    def __init__(self, area, library, on_error, deinterlace=False):
        self.area = area
        self.on_error = on_error
        self.lock = Lock()
        self.pending = None
        self.scheduled = False
        self.closed = False
        self.deinterlace = deinterlace
        self.field_timer = 0
        self.presented = 0
        self.first_presentation = self.last_presentation = None
        self.lib = ctypes.CDLL(str(library))
        self.lib.rk_nv15_open.argtypes = [ctypes.c_ulong]
        self.lib.rk_nv15_open.restype = ctypes.c_void_p
        self.lib.rk_nv15_draw.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 12 + [ctypes.c_float] * 4
        self.lib.rk_nv15_draw.restype = ctypes.c_int
        self.lib.rk_nv15_close.argtypes = [ctypes.c_void_p]
        self.lib.rk_nv15_close.restype = None
        self.handle = self.lib.rk_nv15_open(GdkX11.X11Window.get_xid(area.get_window()))
        if not self.handle:
            raise RuntimeError("Could not initialize the NV15 display on X11")

        self.sink = Gst.ElementFactory.make("appsink", "main10-screen")
        caps = "video/x-raw(memory:DMABuf),format=DMA_DRM,drm-format="
        caps += "YUYV" if deinterlace else "NV15,rk3288-crop-x=(int)[0,4096],rk3288-crop-y=(int)[0,2304]"
        self.sink.props.caps = Gst.Caps.from_string(caps)
        self.sink.props.emit_signals = True
        self.sink.props.enable_last_sample = False
        self.sink.props.max_buffers = 1
        self.sink.props.drop = True
        self.sink.connect("propose-allocation", self.allocation)
        self.sink.connect("new-sample", self.queue, "pull-sample")
        self.sink.connect("new-preroll", self.queue, "pull-preroll")

    @staticmethod
    def allocation(_sink, query):
        query.add_allocation_meta(GstVideo.video_meta_api_get_type(), None)
        query.add_allocation_pool(None, 0, 4, 0)
        return True

    def queue(self, sink, signal):
        sample = sink.emit(signal)
        with self.lock:
            if sample is not None and not self.closed:
                self.pending = (sample, signal == "pull-sample")
                if not self.scheduled:
                    self.scheduled = True
                    GLib.idle_add(self.present_pending)
        return Gst.FlowReturn.OK

    def present_pending(self):
        with self.lock:
            pending = self.pending
            self.pending = None
            self.scheduled = False
        if pending is not None and not self.closed:
            sample, playing = pending
            self.cancel_field()
            buffer = sample.get_buffer()
            flags = int(buffer.get_flags())
            field = -1
            if self.deinterlace and flags & int(GstVideo.VideoBufferFlags.INTERLACED):
                field = 0 if flags & int(GstVideo.VideoBufferFlags.TFF) else 1
            start = monotonic()
            if self.present(sample, field, playing) and playing and field >= 0:
                if not flags & int(GstVideo.VideoBufferFlags.ONEFIELD):
                    duration = buffer.duration
                    if not 0 < duration < Gst.SECOND:
                        _, numerator, denominator = sample.get_caps().get_structure(0).get_fraction("framerate")
                        if numerator and denominator:
                            duration = denominator * Gst.SECOND / numerator
                    if 0 < duration < Gst.SECOND:
                        delay = max(1, round(duration / 2_000_000 - (monotonic() - start) * 1000))
                        self.field_timer = GLib.timeout_add(delay, self.present_second, sample, 1 - field)
        return GLib.SOURCE_REMOVE

    def present_second(self, sample, field):
        self.field_timer = 0
        with self.lock:
            superseded = self.pending is not None or self.closed
        if not superseded:
            self.present(sample, field, True)
        return GLib.SOURCE_REMOVE

    def cancel_field(self):
        if self.field_timer:
            GLib.source_remove(self.field_timer)
            self.field_timer = 0

    def present(self, sample, field, count):
        try:
            self.draw(sample, field)
        except RuntimeError as error:
            self.on_error(str(error))
            return False
        if count:
            self.presented += 1
            self.last_presentation = monotonic()
            if self.first_presentation is None:
                self.first_presentation = self.last_presentation
        return True

    def draw(self, sample, field):
        buffer = sample.get_buffer()
        meta = GstVideo.buffer_get_video_meta(buffer)
        if not meta or meta.n_planes != (1 if self.deinterlace else 2) or buffer.n_memory() != 1:
            raise RuntimeError("Unsupported decoder DMA-BUF layout")
        memory = buffer.peek_memory(0)
        if not GstAllocators.is_dmabuf_memory(memory):
            raise RuntimeError("The video decoder did not export a DMA-BUF")
        size, offset, _ = memory.get_sizes()
        y_offset = meta.offset[0]
        stride = meta.stride[0]
        # The decoder can leave right and bottom padding in the exported buffer.
        # The negotiated caps give the visible rectangle.
        caps = sample.get_caps().get_structure(0)
        width_ok, width = caps.get_int("width")
        height_ok, height = caps.get_int("height")
        _, crop_x = caps.get_int("rk3288-crop-x")
        _, crop_y = caps.get_int("rk3288-crop-y")
        right, bottom = crop_x + width, crop_y + height
        if (not width_ok or not height_ok or width <= 0 or height <= 0 or stride <= 0
                or not 0 <= crop_x < right <= meta.width or not 0 <= crop_y < bottom <= meta.height
                or stride % 4):
            raise RuntimeError("Unsupported decoder frame dimensions or stride")
        uv_row = -1
        if self.deinterlace:
            if stride < ((width + 1) // 2) * 4 or y_offset + height * stride > size:
                raise RuntimeError("Unsupported YUYV buffer layout")
        else:
            uv_offset = meta.offset[1]
            if (stride < ((right + 3) // 4) * 5 or meta.stride[1] != stride
                    or uv_offset - y_offset < bottom * stride or (uv_offset - y_offset) % stride
                    or uv_offset + ((bottom + 1) // 2) * stride > size):
                raise RuntimeError("Unsupported NV15 buffer layout")
            uv_row = (uv_offset - y_offset) // stride

        color = GstVideo.VideoColorimetry()
        color.from_string(caps.get_string("colorimetry") or ("bt709" if height >= 720 else "bt601"))
        matrix = GstVideo.VideoColorMatrix.get_Kr_Kb(color.matrix)
        kr, kb = matrix[1:] if matrix[0] else (0.2126, 0.0722)
        pq_peak = 0.0
        if (color.transfer == GstVideo.VideoTransferFunction.SMPTE2084
                and color.primaries == GstVideo.VideoColorPrimaries.BT2020):
            # Static HDR10 metadata is in nits. Use a 1000-nit default.
            cll = (caps.get_string("content-light-level") or "").partition(":")[0]
            peak = int(cll) if cll.isdecimal() and int(cll) > 0 else 1000
            pq_peak = min(10000, max(400, peak)) / 100.0
        par = caps.get_fraction("pixel-aspect-ratio")
        aspect = par[1] / par[2] if par[0] and par[2] else 1.0
        if not self.lib.rk_nv15_draw(
            self.handle, GstAllocators.dmabuf_memory_get_fd(memory), offset + y_offset,
            stride, uv_row, width, height, crop_x, crop_y,
            max(1, self.area.get_allocated_width()), max(1, self.area.get_allocated_height()),
            color.range == FULL_RANGE, field, kr, kb, aspect, pq_peak,
        ):
            raise RuntimeError("Could not present the decoded frame")

    def close(self):
        self.cancel_field()
        with self.lock:
            self.closed = True
            self.pending = None
        if self.handle:
            self.lib.rk_nv15_close(self.handle)
            self.handle = None

    def average_fps(self):
        if self.presented > 1 and self.last_presentation > self.first_presentation:
            return (self.presented - 1) / (self.last_presentation - self.first_presentation)
        return 0.0
