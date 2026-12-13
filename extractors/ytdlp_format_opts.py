"""yt-dlp format and postprocessor option builders for downloads."""

from .ffmpeg_filters import (
    AUDIO_DENOISE_FILTER,
    AUDIO_DYNAUDNORM_FILTER,
    AUDIO_LOUDNORM_FILTER,
    DENOISE_PREROLL,
    FILTER_PASS_KEY,
    STABILIZE_PREROLL,
    VIDEO_DENOISE_FILTER,
    VIDEO_SHARPEN_FILTER,
)


def build_video_opts(
    video_quality,
    video_container='mp4',
    denoise_video=False,
    stabilize_video=False,
    sharpen_video=False,
    normalize_video_audio=False,
    denoise_video_audio=False,
):
    """Build video-specific yt-dlp options with optional FFmpeg filters."""
    quality_text = video_quality.lower() if video_quality else 'best'

    if 'best' in quality_text:
        format_str = 'bestvideo*+bestaudio/best'
    elif '2160' in quality_text or '4k' in quality_text:
        format_str = 'bestvideo[height<=2160]+bestaudio/bestvideo*+bestaudio/best'
    elif '1440' in quality_text:
        format_str = 'bestvideo[height<=1440]+bestaudio/bestvideo*+bestaudio/best'
    elif '1080' in quality_text:
        format_str = 'bestvideo[height<=1080]+bestaudio/bestvideo*+bestaudio/best'
    elif '720' in quality_text:
        format_str = 'bestvideo[height<=720]+bestaudio/bestvideo*+bestaudio/best'
    elif '480' in quality_text:
        format_str = 'bestvideo[height<=480]+bestaudio/bestvideo*+bestaudio/best'
    elif '360' in quality_text:
        format_str = 'bestvideo[height<=360]+bestaudio/bestvideo*+bestaudio/best'
    else:
        format_str = 'best'

    opts = {
        'format': format_str,
        'merge_output_format': video_container,
    }

    video_filters = []
    audio_filters = []

    if denoise_video:
        video_filters.append(VIDEO_DENOISE_FILTER)
    if stabilize_video:
        video_filters.append('deshake')
    if sharpen_video:
        video_filters.append(VIDEO_SHARPEN_FILTER)
    if denoise_video_audio:
        audio_filters.append(AUDIO_DENOISE_FILTER)
    if normalize_video_audio:
        audio_filters.append(AUDIO_LOUDNORM_FILTER)

    if not video_filters and not audio_filters:
        return opts

    opts['postprocessors'] = opts.get('postprocessors', [])
    container_lower = video_container.lower()

    # Build per-stream codec args: only re-encode a stream when a filter actually
    # touches it.  Re-encoding a stream with no filter wastes time and causes an
    # unnecessary generation loss (lossy → encode → lossy).
    if video_filters:
        if container_lower == 'webm':
            video_codec_args = [
                '-c:v', 'libvpx-vp9', '-crf', '30', '-b:v', '0',
                '-deadline', 'good', '-cpu-used', '4', '-row-mt', '1',
            ]
        elif container_lower == 'avi':
            video_codec_args = ['-c:v', 'mpeg4', '-q:v', '3']
        elif container_lower == 'flv':
            video_codec_args = ['-c:v', 'flv1', '-q:v', '3']
        else:  # mp4, mkv, mov
            # 'faster' takes about half the time of 'medium' at a similar size.
            video_codec_args = ['-c:v', 'libx264', '-preset', 'faster', '-crf', '22']
    else:
        video_codec_args = ['-c:v', 'copy']

    if audio_filters:
        if container_lower == 'webm':
            audio_codec_args = ['-c:a', 'libopus', '-b:a', '192k']
        elif container_lower in ('avi', 'flv'):
            audio_codec_args = ['-c:a', 'mp3', '-b:a', '192k']
        else:  # mp4, mkv, mov
            audio_codec_args = ['-c:a', 'aac', '-b:a', '192k']
    else:
        audio_codec_args = ['-c:a', 'copy']

    if video_filters:
        # The download thread runs these in parallel chunks (filter_pass.py): deshake
        # uses one core, so a single FFmpeg pass left the others idle.
        opts[FILTER_PASS_KEY] = {
            'video_filters': ','.join(video_filters),
            'audio_filters': ','.join(audio_filters),
            'video_codec_args': video_codec_args,
            'audio_codec_args': audio_codec_args,
            'preroll': (STABILIZE_PREROLL if stabilize_video
                        else DENOISE_PREROLL if denoise_video else 0.0),
        }
        return opts

    # Audio filters only: FFmpegVideoConvertor skips files already in the target
    # container (always the case after merge_output_format), so the filters would
    # never run. FFmpegCopyStream always re-runs ffmpeg in place; our per-stream
    # codec args come after its "-c copy" and therefore override it where needed.
    opts['postprocessors'].append({'key': 'FFmpegCopyStream'})

    ffmpeg_args = ['-af', ','.join(audio_filters), *video_codec_args, *audio_codec_args]

    opts['postprocessor_args'] = {'copystream': ffmpeg_args}
    return opts


_AUDIO_ENCODERS = {
    'mp3': 'libmp3lame',
    'aac': 'aac',
    'm4a': 'aac',
    'opus': 'libopus',
    'vorbis': 'libvorbis',
    'flac': 'flac',
    'alac': 'alac',
    'wav': 'pcm_s16le',
}
_LOSSLESS_CODECS = {'flac', 'alac', 'wav'}


def _audio_encode_args(codec, quality):
    """ffmpeg args to re-encode the audio stream in its existing codec."""
    args = ['-c:a', _AUDIO_ENCODERS.get(codec, codec)]
    if codec in _LOSSLESS_CODECS:
        return args
    # '0' means "best" in the UI (Lossless entry); use a high fixed bitrate.
    bitrate = quality if str(quality).isdigit() and int(quality) > 10 else '320'
    return [*args, '-b:a', f'{bitrate}k']


def build_audio_opts(
    audio_codec,
    audio_quality,
    embed_thumbnail,
    normalize_audio,
    denoise_audio,
    dynamic_normalization,
):
    """Build audio-specific yt-dlp options with optional FFmpeg filters."""
    opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': audio_codec.lower(),
            'preferredquality': audio_quality,
        }],
    }

    audio_filters = []
    if denoise_audio:
        audio_filters.append(AUDIO_DENOISE_FILTER)
    # The UI exposes these as independent checkboxes; dynamic normalization is
    # the alternative to EBU R128, so it wins if both are ticked.
    if dynamic_normalization:
        audio_filters.append(AUDIO_DYNAUDNORM_FILTER)
    elif normalize_audio:
        audio_filters.append(AUDIO_LOUDNORM_FILTER)

    if audio_filters:
        # Filters can't ride on FFmpegExtractAudio: when the source already uses
        # the target codec it stream-copies (ffmpeg rejects -af with -c copy) or
        # skips the file entirely.  Apply them in a dedicated in-place pass.
        opts['postprocessors'].append({'key': 'FFmpegCopyStream'})
        opts['postprocessor_args'] = {
            'copystream': [
                '-af', ','.join(audio_filters),
                *_audio_encode_args(audio_codec.lower(), audio_quality),
            ],
        }

    # Metadata must be written before the thumbnail is embedded so that tag
    # fields (title, artist, album, etc.) are already present when artwork is
    # injected.  This matches yt-dlp's own canonical postprocessor ordering.
    opts['postprocessors'].append({'key': 'FFmpegMetadata'})
    if embed_thumbnail:
        opts['postprocessors'].append({'key': 'EmbedThumbnail'})
        opts['writethumbnail'] = True

    return opts
