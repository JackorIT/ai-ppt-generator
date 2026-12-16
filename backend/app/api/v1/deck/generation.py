import uuid

from arq.connections import ArqRedis
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sse import event_stream_response
from app.api.v1.deck._shared import QueueDep, SessionDep, _ensure_idle
from app.api.v1.projects import OwnedProject
from app.models.project import Project
from app.schemas.deck import DeckEvent, DeckGenerateAccepted, DeckGenerateRequest
from app.services.deck import (
    clear_cancel,
    deck_events,
    deck_status,
    load_slides,
    request_cancel,
    reset_slide_for_regeneration,
    sync_slides,
)
from app.services.usage import record_event

_PREFIX = "/projects/{project_id}/deck"
router = APIRouter(prefix=_PREFIX, tags=["deck"])
events_router = APIRouter(prefix=_PREFIX, tags=["deck"])


def _ensure_confirmed(project: Project) -> None:
    """确保大纲已确认，未确认不允许生成页面（409）"""
    if project.outline is None or project.outline.status != "confirmed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请先确认大纲再生成页面",
        )


async def _enqueue(
    queue: ArqRedis,
    session: AsyncSession,
    project: Project,
    slide_ids: list[uuid.UUID],
    *,
    previous_status: str,
) -> str:
    # 取消标记由发起方清理：新一轮生成理应从干净状态开始，
    # 放在任务里清会与「先取消再立刻重发」的时序抢跑。
    """清理取消标记后把页面生成任务投递到 ARQ 队列。

    入队失败时显式恢复 project.status（状态已在入队前提交，rollback 无效），返回 503；
    任务已存在返回 409"""
    await clear_cancel(project.id)
    job_id = f"deck-{project.id}-{uuid.uuid4().hex}"
    try:
        job = await queue.enqueue_job(
            "generate_deck",
            str(project.id),
            [str(slide_id) for slide_id in slide_ids],
            _job_id=job_id,
        )
    except RedisError as error:
        # 入队前已 commit 为 generating；rollback 无效，须显式恢复原状态
        project.status = previous_status
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="任务队列暂时不可用",
        ) from error
    if job is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务已存在")
    return job_id


@router.post(
    "/generate",
    response_model=DeckGenerateAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_deck(
    body: DeckGenerateRequest,
    project: OwnedProject,
    session: SessionDep,
    queue: QueueDep,
) -> DeckGenerateAccepted:
    """并发生成整份 PPT 页面：同步页面记录 → 入队 → SSE 推送开始事件。

    body: regenerate_all=false 时断点续跑，已 ready 的页面保留；true 则整份重做。
    副作用：增删/重置 slides 行，project.status=generating，写 usage_events，
    入队 generate_deck，SSE 推送 slide_started。
    409：大纲未确认/有页正在生成/全部已生成/任务已存在；503：队列不可用。立即返回 202"""
    _ensure_confirmed(project)
    _ensure_idle(await load_slides(session, project.id))

    pending = await sync_slides(session, project, regenerate_all=body.regenerate_all)
    slides = await load_slides(session, project.id)
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="所有页面均已生成，如需重做请选择整份重新生成",
        )

    pending_ids = [slide.id for slide in pending]
    previous_status = project.status
    project.status = "generating"
    await record_event(session, "deck_generate", user_id=project.user_id)
    await session.commit()

    job_id = await _enqueue(
        queue, session, project, pending_ids, previous_status=previous_status
    )
    await deck_events.publish(
        project.id,
        DeckEvent(
            type="slide_started",
            status="generating",
            progress=0,
            message=f"{len(pending_ids)} 页已进入队列",
            ready=sum(1 for slide in slides if slide.status == "ready"),
            total=len(slides),
        ),
    )
    return DeckGenerateAccepted(job_id=job_id, total=len(slides), pending=len(pending_ids))


@router.post(
    "/slides/{slide_id}/retry",
    response_model=DeckGenerateAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_slide(
    slide_id: uuid.UUID,
    project: OwnedProject,
    session: SessionDep,
    queue: QueueDep,
) -> DeckGenerateAccepted:
    """单页重新生成：把该页重置为 pending，清空内容后单独入队。

    不写统计事件、不推送 SSE（进度仍可通过 deck/events 快照观察）。
    404：页面不存在；409：该页生成中/大纲未确认/任务已存在；503：队列不可用"""
    _ensure_confirmed(project)
    slides = await load_slides(session, project.id)
    target = next((slide for slide in slides if slide.id == slide_id), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="页面不存在")
    if target.status == "generating":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该页正在生成中")

    # 重试等价于把这一页退回待生成，走的仍是整份生成那条路径
    previous_status = project.status
    reset_slide_for_regeneration(target, layout_mode=project.layout_mode)
    project.status = "generating"
    await session.commit()

    job_id = await _enqueue(
        queue, session, project, [slide_id], previous_status=previous_status
    )
    return DeckGenerateAccepted(job_id=job_id, total=len(slides), pending=1)


@router.post("/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_deck(project: OwnedProject, session: SessionDep) -> Response:
    """软取消页面生成：在 Redis 写取消标记（TTL 30 分钟）。

    Worker 在每页开始前检查，当前页跑完再停止，不中途丢弃已生成内容；不改数据库。
    409：当前没有生成任务。返回 202"""
    slides = await load_slides(session, project.id)
    if deck_status(slides, project_status=project.status) != "generating":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前没有生成任务")
    await request_cancel(project.id)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@events_router.get("/events")
async def stream_deck_events(
    request: Request,
    project: OwnedProject,
    session: SessionDep,
) -> StreamingResponse:
    """SSE 实时推送页面生成进度（需 Bearer token，用 fetch 而非 EventSource）。

    首帧快照包含 ready/failed/total 与进度；终止帧为 completed/cancelled/failed。
    断线重连先从 Redis 快照恢复，避免进度回退"""
    slides = await load_slides(session, project.id)
    current = deck_status(slides, project_status=project.status)
    ready = sum(1 for slide in slides if slide.status == "ready")
    failed = sum(1 for slide in slides if slide.status == "failed")
    return event_stream_response(
        request,
        stream=deck_events,
        key=project.id,
        fallback=DeckEvent(
            type="snapshot",
            status=current,
            progress=int((ready + failed) * 100 / len(slides)) if slides else 0,
            message="等待生成任务",
            ready=ready,
            failed=failed,
            total=len(slides),
        ),
        terminal_types={"completed", "cancelled", "failed"},
    )
