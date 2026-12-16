"""SQLAlchemy ORM 实体汇总，对应数据库中的六张表：

- users：登录账号与管理员标记
- projects：PPT 项目，归属某个用户
- project_sources：项目的输入材料（主题 / 长文本 / 上传文档）
- project_outlines：每个项目唯一一条的可编辑大纲
- slides：大纲每一页对应的正式页面内容
- usage_events：线上访问与使用事件，供管理员统计

关系：User 1—N Project；Project 1—N ProjectSource、1—1 ProjectOutline、1—N Slide；
UsageEvent 可选关联 User。表结构由 alembic/versions 下的迁移维护。
"""

from app.models.project import Project, ProjectOutline, ProjectSource
from app.models.slide import Slide
from app.models.usage_event import UsageEvent
from app.models.user import User

__all__ = ["Project", "ProjectOutline", "ProjectSource", "Slide", "UsageEvent", "User"]
