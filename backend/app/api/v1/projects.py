import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Path, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session
from app.domain.theme import (
    dump_overrides,
    empty_overrides,
    fonts_are_whitelisted,
    load_themes,
    resolve_project_theme,
)
from app.ingest.base import UnsupportedDocument
from app.ingest.upload import UploadRejected
from app.models.project import Project, ProjectSource
from app.models.user import User
from app.schemas.project import (
    ProjectCreate,
    ProjectDetail,
    ProjectPublic,
    ProjectThemeUpdate,
    ProjectUpdate,
    SourcePublic,
    TextSourceCreate,
)
from app.services.deck import load_slides, refresh_slide_issues
from app.services.sources import add_document_source, add_text_source, delete_source

router = APIRouter(prefix="/projects", tags=["projects"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _ensure_known_theme(theme_id: str | None) -> None:
    """校验主题预设 ID 是否存在于 shared/themes，否则 422。"""
    if theme_id is not None and theme_id not in load_themes():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"未知主题：{theme_id}",
        )


def _ensure_outline_unlocked(project: Project) -> None:
    # 已确认大纲对应一组确定的输入与参数；允许它们静默变化会让确认失去意义。
    """大纲已确认时禁止再改输入材料或生成参数，否则 409。"""
    if project.outline is not None and project.outline.status == "confirmed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请先取消确认大纲",
        )


async def get_owned_project(
    project_id: Annotated[uuid.UUID, Path()],
    session: SessionDep,
    current_user: CurrentUser,
) -> Project:
    """按 project_id + 当前用户查询项目，作为所有项目子接口的统一入口。

    项目不存在或不属于当前用户时统一抛 404，不泄露他人项目是否存在"""
    result = await session.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="项目不存在")
    return project


OwnedProject = Annotated[Project, Depends(get_owned_project)]


@router.post("", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreate, session: SessionDep, current_user: CurrentUser
) -> Project:
    """创建一个 PPT 项目并绑定到当前用户。

    body: page_count(5~20)、tone(语气)、theme_id(主题预设)、
    layout_mode(fixed 槽位/flex 布局树)、content_density(文字量) 等。
    副作用：写 projects 表，user_id 取当前登录用户。
    422：theme_id 不在预设列表中。返回 201 与项目详情"""
    _ensure_known_theme(body.theme_id)

    project = Project(user_id=current_user.id, **body.model_dump())
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project


@router.get("", response_model=list[ProjectPublic])
async def list_projects(session: SessionDep, current_user: CurrentUser) -> list[Project]:
    """列出当前用户的全部项目，按 updated_at 倒序。

    只查 Project.user_id == 当前用户.id，其他用户的项目不会出现"""
    result = await session.execute(
        select(Project)
        .where(Project.user_id == current_user.id)
        .order_by(Project.updated_at.desc())
    )
    return list(result.scalars())


@router.get("/{project_id}", response_model=ProjectDetail)
async def get_project(project: OwnedProject) -> Project:
    """获取项目详情（含输入材料 sources 列表）。

    404：项目不存在或不属于当前用户（由 OwnedProject 保证用户隔离）"""
    return project


@router.patch("/{project_id}", response_model=ProjectDetail)
async def update_project(
    body: ProjectUpdate, project: OwnedProject, session: SessionDep
) -> Project:
    """部分更新项目字段（标题、页数、语气、受众等）。

    副作用：写 projects；theme_id 变化时清空 theme_overrides，避免旧主题覆盖残留。
    409：大纲已确认，此时修改生成参数会让确认结果失效；422：未知主题"""
    _ensure_outline_unlocked(project)
    _ensure_known_theme(body.theme_id)

    data = body.model_dump(exclude_unset=True)
    if "theme_id" in data and data["theme_id"] != project.theme_id:
        project.theme_overrides = empty_overrides()
    for field, value in data.items():
        setattr(project, field, value)

    await session.commit()
    await session.refresh(project)
    return project


@router.patch("/{project_id}/theme", response_model=ProjectDetail)
async def update_project_theme(
    body: ProjectThemeUpdate, project: OwnedProject, session: SessionDep
) -> Project:
    """修改主题预设或细粒度主题覆盖（字体、配色等）。

    与 update_project 不同，大纲确认后仍可换主题。
    body: theme_id 可选；overrides 中字体必须来自系统白名单。
    副作用：写 projects 的主题字段，并对所有已完成的页面重算质量检查（slides.issues）。
    422：未传字段、未知主题或字体不在白名单"""
    fields = body.model_fields_set
    if not fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="请提供 theme_id 或 overrides",
        )

    if "theme_id" in fields and body.theme_id is not None:
        _ensure_known_theme(body.theme_id)
        if body.theme_id != project.theme_id:
            project.theme_id = body.theme_id
            project.theme_overrides = empty_overrides()

    if "overrides" in fields:
        if body.overrides is None:
            project.theme_overrides = empty_overrides()
        else:
            if body.overrides.fonts is not None and not fonts_are_whitelisted(body.overrides.fonts):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="字体须选自系统提供的字体对",
                )
            project.theme_overrides = dump_overrides(body.overrides)

    theme = resolve_project_theme(project)
    slides = await load_slides(session, project.id)
    for slide in slides:
        if slide.status == "ready" and slide.blocks:
            refresh_slide_issues(slide, theme=theme)

    await session.commit()
    await session.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_project(project: OwnedProject, session: SessionDep) -> None:
    """删除项目及其全部关联数据（材料、大纲、页面由数据库级联删除）。

    注意：不会删除对象存储中的原始文档/图片文件。返回 204"""
    await session.delete(project)
    await session.commit()


@router.post(
    "/{project_id}/sources",
    response_model=SourcePublic,
    status_code=status.HTTP_201_CREATED,
)
async def create_text_source(
    body: TextSourceCreate, project: OwnedProject, session: SessionDep
) -> ProjectSource:
    """为项目添加一份文本输入材料。

    body: kind=topic 时整段内容作为一个 section；kind=text 时按纯文本解析切分。
    副作用：写 project_sources（sections、warnings、char_count）。
    409：大纲已确认，此时不能再改变输入材料。返回 201"""
    _ensure_outline_unlocked(project)
    return await add_text_source(session, project, body)


@router.post(
    "/{project_id}/sources/upload",
    response_model=SourcePublic,
    status_code=status.HTTP_201_CREATED,
)
async def upload_source(
    project: OwnedProject,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
) -> ProjectSource:
    """上传文档作为项目输入材料（multipart/form-data）。

    file 为 PDF/Word/Markdown/TXT 等；副作用：文件写入 uploads/{user_id}/{project_id}/ 下，
    并写 project_sources（storage_key、size_bytes、解析出的小节等）。
    409：大纲已确认；422：文件类型不支持或超过大小上限。返回 201"""
    _ensure_outline_unlocked(project)
    data = await file.read()
    try:
        return await add_document_source(
            session, project, file.filename or "", file.content_type, data
        )
    except (UploadRejected, UnsupportedDocument) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error


@router.delete(
    "/{project_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_source(source_id: uuid.UUID, project: OwnedProject, session: SessionDep) -> None:
    """删除一份输入材料及其对应的存储文件。

    先按 storage_key 删除文件，再删 project_sources 行。
    409：大纲已确认；404：材料不存在或不属于该项目。返回 204"""
    _ensure_outline_unlocked(project)
    result = await session.execute(
        select(ProjectSource).where(
            ProjectSource.id == source_id, ProjectSource.project_id == project.id
        )
    )
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="输入材料不存在")

    await delete_source(session, source)
