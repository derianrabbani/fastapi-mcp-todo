"""
FastAPI ToDo application (SQLite-backed).

Provides CRUD endpoints to manage a simple ToDo list.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Generator, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field

from fastapi_mcp import FastApiMCP

DB_PATH = os.getenv("TODO_DB_PATH", "todos.db")

app = FastAPI(
    title="ToDo API",
    description="A simple CRUD ToDo API backed by SQLite.",
    version="1.0.0",
)


# --- Pydantic schemas (request/response models) ---

class TodoBase(BaseModel):
    content: str = Field(..., min_length=1, max_length=500, description="ToDo content")
    completed: bool = Field(False, description="Completion status")


class TodoCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=500, description="ToDo content")


class TodoUpdate(BaseModel):
    content: Optional[str] = Field(
        None, min_length=1, max_length=500, description="Updated ToDo content"
    )
    completed: Optional[bool] = Field(None, description="Updated completion status")


class Todo(TodoBase):
    todo_id: int = Field(..., ge=1, description="Primary key ID")


# --- Database helpers ---

def _connect() -> sqlite3.Connection:
    # Create a new connection per request; enable Row mapping for dict-like access.
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _db_session() -> Generator[sqlite3.Connection, None, None]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_db() -> Generator[sqlite3.Connection, None, None]:
    # Dependency wrapper for FastAPI; yields a live connection.
    with _db_session() as conn:
        yield conn


def init_db() -> None:
    # Create the todos table if it doesn't exist yet.
    with _db_session() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS todos (
                todo_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                content   TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0
            )
            """
        )


def _row_to_todo(row: sqlite3.Row) -> Todo:
    return Todo(
        todo_id=int(row["todo_id"]),
        content=str(row["content"]),
        completed=bool(row["completed"]),
    )


@app.on_event("startup")
def on_startup() -> None:
    init_db()


# --- Routes ---

@app.get("/", tags=["root"])
def root() -> dict[str, str]:
    return {"message": "Welcome to the ToDo API"}


@app.get("/todos", response_model=List[Todo], tags=["todos"], operation_id="get_all_todos")
def get_all_todos(db: sqlite3.Connection = Depends(get_db)) -> List[Todo]:
    rows = db.execute(
        "SELECT todo_id, content, completed FROM todos ORDER BY todo_id ASC"
    ).fetchall()
    return [_row_to_todo(r) for r in rows]


@app.get("/todos/{todo_id}", response_model=Todo, tags=["todos"], operation_id="get_todo")
def get_todo(todo_id: int, db: sqlite3.Connection = Depends(get_db)) -> Todo:
    row = db.execute(
        "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
        (todo_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")
    return _row_to_todo(row)


@app.post("/todos", response_model=Todo, status_code=status.HTTP_201_CREATED, tags=["todos"], operation_id="create_todo")
def create_todo(payload: TodoCreate, db: sqlite3.Connection = Depends(get_db)) -> Todo:
    cursor = db.execute(
        "INSERT INTO todos (content, completed) VALUES (?, ?)",
        (payload.content, 0),
    )
    todo_id = int(cursor.lastrowid)
    row = db.execute(
        "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
        (todo_id,),
    ).fetchone()
    return _row_to_todo(row)


@app.put("/todos/{todo_id}", response_model=Todo, tags=["todos"], operation_id="update_todo")
def update_todo(
    todo_id: int, payload: TodoUpdate, db: sqlite3.Connection = Depends(get_db)
) -> Todo:
    existing = db.execute(
        "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
        (todo_id,),
    ).fetchone()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")

    new_content = payload.content if payload.content is not None else str(existing["content"])
    new_completed = (
        int(payload.completed) if payload.completed is not None else int(existing["completed"])
    )

    db.execute(
        "UPDATE todos SET content = ?, completed = ? WHERE todo_id = ?",
        (new_content, new_completed, todo_id),
    )

    row = db.execute(
        "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
        (todo_id,),
    ).fetchone()
    return _row_to_todo(row)


@app.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["todos"], operation_id="delete_todo")
def delete_todo(todo_id: int, db: sqlite3.Connection = Depends(get_db)) -> Response:
    cursor = db.execute("DELETE FROM todos WHERE todo_id = ?", (todo_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# if __name__ == "__main__":
#     # Local dev entrypoint: `python main.py`
#     import uvicorn
mcp = FastApiMCP(app, include_operations=["get_all_todos", "get_todo", "create_todo", "update_todo", "delete_todo"])
mcp.mount()

    # uvicorn.run(app, host="127.0.0.1", port=8000)
