"""Helpers shared by the production agents."""
from __future__ import annotations

from app.models import Script, Storyboard, Video, Voiceover
from app.orchestrator.base import PermanentError, StageContext


def current_video(ctx: StageContext) -> Video:
    video = ctx.db.get(Video, ctx.run.video_id) if ctx.run.video_id else None
    if video is None:
        raise PermanentError("This run has no video yet: the Scriptwriter stage creates it")
    return video


def video_script(ctx: StageContext, video: Video) -> Script:
    script = ctx.db.get(Script, video.script_id) if video.script_id else None
    if script is None:
        raise PermanentError("The video has no script")
    return script


def video_storyboard(ctx: StageContext, video: Video) -> Storyboard:
    sb = ctx.db.get(Storyboard, video.storyboard_id) if video.storyboard_id else None
    if sb is None or not sb.scenes:
        raise PermanentError("The video has no storyboard: run the Animation Director first")
    return sb


def video_voiceover(ctx: StageContext, video: Video) -> Voiceover:
    vo = ctx.db.get(Voiceover, video.voiceover_id) if video.voiceover_id else None
    if vo is None or not vo.file_path:
        raise PermanentError("The video has no voiceover: run the Voiceover stage first")
    return vo
