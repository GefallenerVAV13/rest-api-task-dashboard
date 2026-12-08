from contextlib import asynccontextmanager
from pathlib import Path as FilePath
import re
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Path, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, field_validator

from repository import TaskRepository

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TaskId = Annotated[int, Path(ge=1, le=2**63 - 1)]
CREATED = {
    201: {
        "description": "Задача создана",
        "headers": {"Location": {"description": "Адрес задачи", "schema": {"type": "string"}}},
    }
}
NOT_FOUND = {404: {"description": "Задача не найдена"}}
VERSIONED = {200: {"headers": {
    "ETag": {"description": "Текущая версия задачи", "schema": {"type": "string"}}
}}}
STATIC = FilePath(__file__).with_name("static")


def etag(task_id, version):
    return f'"task-{task_id}-v{version}"'


def match_versions(header, task_id):
    if header is None or header.strip() == "*":
        return None
    pattern = r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"'
    if not re.fullmatch(rf"\s*{pattern}(?:\s*,\s*{pattern})*\s*", header):
        raise HTTPException(400, "Некорректный заголовок If-Match")
    prefix = f'"task-{task_id}-v'
    return {
        int(tag[len(prefix):-1]) for tag in re.findall(pattern, header)
        if re.fullmatch(re.escape(prefix) + r'[1-9][0-9]{0,18}"', tag)
    }


class TaskCreate(BaseModel):
    title: Title


class TaskUpdate(BaseModel):
    done: bool


class Task(BaseModel):
    id: int
    title: str
    done: bool


class Progress(BaseModel):
    total: int
    completed: int
    percent: float


class BatchStatus(BaseModel):
    task_ids: list[Annotated[int, Field(ge=1, le=2**63 - 1)]] = Field(min_length=1, max_length=50)
    done: bool

    @field_validator("task_ids")
    @classmethod
    def unique_ids(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("ID в пакете должны быть уникальными")
        return values


class BatchResult(BaseModel):
    total: int
    tasks: list[Task]


def create_app(repository: TaskRepository) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repository.initialize()
        yield

    app = FastAPI(title="Список учебных задач", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @app.get("/reports/progress", response_model=Progress)
    def get_progress():
        return repository.progress()

    @app.get("/tasks", response_model=list[Task])
    def list_tasks():
        return repository.list()

    @app.post(
        "/tasks", response_model=Task, status_code=201,
        responses=CREATED,
    )
    def create_task(data: TaskCreate, response: Response):
        task = repository.create(data.title)
        response.headers["Location"] = f"/tasks/{task['id']}"
        return task

    @app.post("/tasks/batch-status", response_model=BatchResult,
              responses={404: {"description": "В пакете есть отсутствующие задачи"}})
    def batch_status(data: BatchStatus):
        tasks, missing = repository.batch_set_done(data.task_ids, data.done)
        if missing:
            raise HTTPException(404, {"message": "Пакет отменён", "missing_ids": missing})
        return {"total": len(tasks), "tasks": tasks}

    @app.get(
        "/tasks/{task_id}", response_model=Task,
        responses={**NOT_FOUND, **VERSIONED},
    )
    def get_task(task_id: TaskId, response: Response):
        record = repository.get(task_id)
        if record is None:
            raise HTTPException(404, "Задача не найдена")
        task, version = record
        response.headers["ETag"] = etag(task_id, version)
        return task

    @app.patch("/tasks/{task_id}", response_model=Task,
               responses={**NOT_FOUND, **VERSIONED, 400: {"description": "Некорректный If-Match"},
                          412: {"description": "Версия задачи изменилась"}})
    def update_task(task_id: TaskId, data: TaskUpdate, response: Response,
                    if_match: Annotated[str | None, Header()] = None):
        outcome, record = repository.set_done(task_id, data.done, match_versions(if_match, task_id))
        if outcome == "missing":
            raise HTTPException(404, "Задача не найдена")
        if outcome == "stale":
            raise HTTPException(412, "Версия задачи изменилась. Выполните GET и повторите изменение.")
        task, version = record
        response.headers["ETag"] = etag(task_id, version)
        return task

    @app.delete(
        "/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT,
        responses=NOT_FOUND,
    )
    def delete_task(task_id: TaskId):
        if not repository.delete(task_id):
            raise HTTPException(404, "Задача не найдена")
        return Response(status_code=204)

    return app


app = create_app(TaskRepository("tasks.sqlite3"))
