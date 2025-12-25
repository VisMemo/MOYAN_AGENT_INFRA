from pathlib import Path

from modules.memorization_agent.api.server import _build_ffmpeg_clip_cmd


def test_segment_clip_cmd_uses_duration():
    cmd = _build_ffmpeg_clip_cmd(10.0, 15.0, "/video.mp4", Path("/tmp/out.mp4"))

    assert "-to" not in cmd
    assert "-t" in cmd
    assert cmd[cmd.index("-t") + 1] == "5.000"
    assert cmd[cmd.index("-ss") + 1] == "10.000"
    assert cmd.index("-ss") < cmd.index("-i")
