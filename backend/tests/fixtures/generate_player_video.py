"""Generate a local media test fixture, never a published resource. Run from repo root."""
from pathlib import Path
import av

destination = Path(__file__).resolve().parents[3] / '.runtime' / 'qa' / 'student-playback.mp4'
destination.parent.mkdir(parents=True, exist_ok=True)
with av.open(str(destination), 'w', options={'movflags': 'faststart'}) as output:
    stream = output.add_stream('libx264', rate=10)
    stream.width, stream.height, stream.pix_fmt = 320, 180, 'yuv420p'
    for index in range(120):
        frame = av.VideoFrame(320, 180, 'yuv420p')
        for plane_index, plane in enumerate(frame.planes):
            plane.update(bytes([50 + index if plane_index == 0 else 110 + plane_index * 15]) * plane.buffer_size)
        for packet in stream.encode(frame):
            output.mux(packet)
    for packet in stream.encode():
        output.mux(packet)
print('Generated 12-second local playback fixture; no database records created.')
