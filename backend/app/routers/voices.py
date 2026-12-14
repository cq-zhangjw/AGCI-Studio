"""我的音色库接口：保存 / 列表 / 删除 / 音频快照访问。"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..schemas import VoiceSaveRequest
from ..services import voice_library

router = APIRouter(prefix="/api/voices", tags=["voices"])


@router.get("")
def list_voices():
    return {"voices": voice_library.get_voice_library().list()}


@router.post("")
def save_voice(req: VoiceSaveRequest):
    try:
        return voice_library.get_voice_library().save(
            req.name, req.source_stamp, req.source_file, req.instruct, req.source_text, req.lang
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": str(exc)})


@router.delete("/{voice_id}")
def delete_voice(voice_id: str):
    try:
        voice_library.get_voice_library().delete(voice_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": str(exc)})
    return {"ok": True}


@router.get("/{voice_id}/file")
def voice_file(voice_id: str):
    path = voice_library.get_voice_library().snapshot_path(voice_id)
    if not path:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "音色音频不存在"})
    return FileResponse(path)
