from pathlib import Path
import av


def inspect_video(path: Path, max_duration_ms: int = 3600000) -> dict:
    """Inspect the real container and decode a video/audio frame; no transcoding."""
    try:
        with av.open(str(path)) as container:
            if 'mp4' not in container.format.name.split(','):
                raise ValueError("仅支持真实 MP4 媒体文件")
            if not container.streams.video:
                raise ValueError("文件没有视频轨道")
            if not container.streams.audio:
                raise ValueError("视频没有音轨，请确认文件后再上传")
            video = container.streams.video[0]
            if container.duration is None:
                raise ValueError("无法确定视频时长")
            duration = round(container.duration / 1000)
            if not 0 < duration <= max_duration_ms:
                raise ValueError("视频时长须大于 0 且不超过 60 分钟")
            info = {
                "format": container.format.name, "width": video.width,
                "height": video.height, "video_codec": video.codec_context.name,
                "audio_codec": container.streams.audio[0].codec_context.name,
                "audio_tracks": len(container.streams.audio),
            }
            if next(container.decode(video=0), None) is None:
                raise ValueError("视频轨道无法解码")
        with av.open(str(path)) as container:
            if next(container.decode(audio=0), None) is None:
                raise ValueError("音频轨道无法解码")
        return {"duration_ms": duration, "media_info": info}
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("媒体文件损坏或格式不受支持") from error
