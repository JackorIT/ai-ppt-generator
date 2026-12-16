import uuid
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_queue
from app.api.sse import event_stream_response
from app.api.v1.projects import OwnedProject
from app.core.db import get_session
from app.domain.layout import load_layouts
from app.models.project import Project, ProjectOutline
from app.schemas.outline import (
    OutlineEvent,
    OutlineGenerateAccepted,
    OutlinePublic,
    OutlineRevisionRequest,
    OutlineUpdate,
)
from app.services.outline_inputs import migrate_outline_signature, outline_input_matches
from app.services.outline_progress import outline_events, publish_outline_event
from app.services.usage import record_event

router = APIRouter(prefix="/projects/{project_id}/outline", tags=["outline"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]
QueueDep = Annotated[ArqRedis, Depends(get_queue)]


def _outline_or_404(project: Project) -> ProjectOutline:
    """取项目大纲；还没有大纲记录时返回 404"""
    if project.outline is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="尚未生成大纲")
    return project.outline


def _ensure_revision(outline: ProjectOutline, revision: int) -> None:
    """校验乐观锁版本号，不一致返回 409，避免覆盖其他标签页的修改"""
    if outline.revision != revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="大纲已被其他操作更新，请刷新后重试",
        )


def _ensure_draft(outline: ProjectOutline) -> None:
    """确保大纲处于可编辑草稿态；confirmed/generating/failed 均返回 409"""
    if outline.status != "draft":
        detail = "请先取消确认" if outline.status == "confirmed" else "当前大纲不可编辑"
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _validate_pages(project: Project, pages: list) -> None:
    """校验提交的大纲：布局 ID 必须存在，页数必须等于项目设定的页数"""
    valid_layouts = load_layouts()
    invalid = sorted({page.layout_id for page in pages if page.layout_id not in valid_layouts})
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"大纲包含未知布局：{'、'.join(invalid)}",
        )
    if len(pages) != project.page_count:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"大纲必须包含 {project.page_count} 页",
        )


@router.get("", response_model=OutlinePublic)
async def get_outline(project: OwnedProject) -> ProjectOutline:
    """获取项目大纲（标题、页面目标、要点、布局等 JSON 结构）。

    404：尚未生成大纲；返回数据包含 revision，供后续编辑做乐观锁校验"""
    return _outline_or_404(project)


@router.post(
    "/generate",
    response_model=OutlineGenerateAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_outline(
    project: OwnedProject,
    session: SessionDep,
    queue: QueueDep,
) -> OutlineGenerateAccepted:
    """生成大纲：落库任务状态 → 写统计事件 → 投递 ARQ 队列 → SSE 推送进度。

    请求成功后立即返回 202，实际生成由 Worker 异步完成，前端通过 /outline/events 接收进度。
    body 无；要求项目至少有一份 char_count > 0 的输入材料。
    副作用：upsert project_outlines（status=generating、job_id），写 usage_events，
    入队 ARQ 任务 generate_outline。
    409：大纲已确认、正在生成或任务已存在；422：没有可用材料；503：Redis 队列不可用"""
    if not project.sources or not any(source.char_count > 0 for source in project.sources):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="请先添加可用于生成大纲的输入材料",
        )
    if project.outline is not None and project.outline.status == "confirmed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="请先取消确认")
    if project.outline is not None and project.outline.status == "generating":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="大纲正在生成")

    job_id = f"outline-{project.id}-{uuid.uuid4().hex}"
    outline = project.outline
    if outline is None:
        outline = ProjectOutline(project_id=project.id)
        session.add(outline)
    outline.status = "generating"
    outline.error = None
    outline.job_id = job_id
    await record_event(session, "outline_generate", user_id=project.user_id)
    await session.commit()

    try:
        job = await queue.enqueue_job(
            "generate_outline",
            str(project.id),
            job_id,
            _job_id=job_id,
        )
    except RedisError as error:
        outline.status = "failed"
        outline.error = "任务队列暂时不可用"
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="任务队列暂时不可用",
        ) from error

    if job is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务已存在")

    await publish_outline_event(
        project.id,
        OutlineEvent(
            type="progress",
            status="generating",
            progress=0,
            message="任务已进入队列",
            revision=outline.revision,
        ),
    )
    return OutlineGenerateAccepted(job_id=job_id)


@router.patch("", response_model=OutlinePublic)
async def update_outline(
    body: OutlineUpdate,
    project: OwnedProject,
    session: SessionDep,
) -> ProjectOutline:
    """保存用户编辑后的大纲，带 revision 乐观锁。

    body: revision（当前版本）+ pages（1~20 页，每页含标题/要点/布局）。
    副作用：整份替换 project_outlines.pages，revision+1。
    404：尚无大纲；409：非草稿态或版本冲突；422：布局未知或页数不符"""
    outline = _outline_or_404(project)
    _ensure_draft(outline)
    _ensure_revision(outline, body.revision)
    _validate_pages(project, body.pages)

    outline.pages = [page.model_dump(mode="json") for page in body.pages]
    outline.revision += 1
    await session.commit()
    await session.refresh(outline)
    return outline


@router.post("/confirm", response_model=OutlinePublic)
async def confirm_outline(
    body: OutlineRevisionRequest,
    project: OwnedProject,
    session: SessionDep,
) -> ProjectOutline:
    """确认大纲，锁定输入材料与生成参数，进入可生成页面的状态。

    body: revision（乐观锁）。确认前会校验输入签名，材料变化后不允许直接确认。
    副作用：project_outlines.status=confirmed、revision+1，project.status=outline_ready。
    409：非草稿态、版本冲突或输入材料已变化"""
    outline = _outline_or_404(project)
    _ensure_draft(outline)
    _ensure_revision(outline, body.revision)
    if not outline_input_matches(project, outline.input_signature):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="生成大纲后输入材料或设置已变化，请重新生成",
        )
    # 匹配到 legacy 签名时升级为当前指纹
    migrated = migrate_outline_signature(project, outline.input_signature)
    if migrated is not None:
        outline.input_signature = migrated
    _validate_pages(project, [*map(_page_from_dict, outline.pages)])

    outline.status = "confirmed"
    outline.revision += 1
    project.status = "outline_ready"
    await session.commit()
    await session.refresh(outline)
    return outline


@router.post("/unconfirm", response_model=OutlinePublic)
async def unconfirm_outline(
    body: OutlineRevisionRequest,
    project: OwnedProject,
    session: SessionDep,
) -> ProjectOutline:
    """取消确认，把大纲退回可编辑草稿态。

    body: revision（乐观锁）。副作用：status=draft、revision+1，project.status=draft。
    409：当前不是已确认状态或版本冲突"""
    outline = _outline_or_404(project)
    if outline.status != "confirmed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="大纲尚未确认")
    _ensure_revision(outline, body.revision)

    outline.status = "draft"
    outline.revision += 1
    project.status = "draft"
    await session.commit()
    await session.refresh(outline)
    return outline


def _page_from_dict(data: dict):
    """把 JSONB 里的一页大纲反序列化为 OutlinePage 领域对象"""
    from app.domain.outline import OutlinePage

    return OutlinePage.model_validate(data)


@router.get("/events")
async def stream_outline_events(
    request: Request,
    project: OwnedProject,
) -> StreamingResponse:
    """SSE 实时推送大纲生成进度（需 Bearer token，EventSource 无法带头故用 fetch）。

    首帧为当前快照：已生成完成的大纲直接给 progress=100；
    后续帧由 Worker 通过 Redis pub/sub 发布（progress/completed/failed）。
    断线重连时先从快照恢复，不会丢失已完成进度"""
    outline = _outline_or_404(project)
    settled = outline.status in {"draft", "confirmed"}
    return event_stream_response(
        request,
        stream=outline_events,
        key=project.id,
        fallback=OutlineEvent(
            type="snapshot",
            status=outline.status,
            progress=100 if settled else 0,
            message="大纲已就绪" if settled else "等待任务进度",
            revision=outline.revision,
        ),
        terminal_types={"completed", "failed"},
    )
