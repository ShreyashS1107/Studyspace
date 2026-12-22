from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.database import Base, ensure_fts_table, get_db
from app.main import app
from app.models.task import AcademicTask
from app.services.planner_service import classify_urgency, get_planner_summary


@pytest.fixture()
def planner_env(tmp_path: Path):
    db_path = tmp_path / "test_planner.db"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    ensure_fts_table(engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_subject(client: TestClient, name: str) -> dict:
    resp = client.post("/api/subjects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def test_create_get_update_delete_task(planner_env):
    client, session_factory = planner_env
    os_subj = _create_subject(client, "Operating Systems")
    due = (_today_utc() + timedelta(days=5)).isoformat()

    # Create via global endpoint
    resp = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": os_subj["id"],
            "title": "CPU Scheduling Lab",
            "description": "Implement RR and SJF",
            "task_type": "Assignment",
            "due_date": due,
            "due_time": "23:59",
            "status": "Pending",
            "priority": "High",
        },
    )
    assert resp.status_code == 201
    task = resp.json()
    assert task["subject_id"] == os_subj["id"]
    assert task["subject_name"] == "Operating Systems"
    assert task["title"] == "CPU Scheduling Lab"
    assert task["due_date"] == due
    assert task["due_time"] == "23:59"
    assert task["status"] == "Pending"
    assert task["priority"] == "High"
    assert task["urgency"] == "upcoming"
    assert task["completed_at"] is None

    # Retrieve single task
    get_resp = client.get(f"/api/planner/tasks/{task['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == task["id"]

    # Create via subject-scoped endpoint
    scoped_resp = client.post(
        f"/api/subjects/{os_subj['id']}/tasks",
        json={
            "title": "Midterm Revision",
            "task_type": "Study Task",
            "due_date": (_today_utc() + timedelta(days=2)).isoformat(),
            "priority": "Medium",
        },
    )
    assert scoped_resp.status_code == 201
    scoped_task = scoped_resp.json()
    assert scoped_task["subject_id"] == os_subj["id"]
    assert scoped_task["urgency"] == "approaching"

    # Subject-scoped list
    subj_list = client.get(f"/api/subjects/{os_subj['id']}/tasks")
    assert subj_list.status_code == 200
    assert len(subj_list.json()) == 2

    # Update status to In Progress, then Completed, then reopen
    prog_resp = client.patch(
        f"/api/planner/tasks/{task['id']}",
        json={"status": "In Progress", "title": "CPU Scheduling Lab v2"},
    )
    assert prog_resp.status_code == 200
    assert prog_resp.json()["status"] == "In Progress"
    assert prog_resp.json()["title"] == "CPU Scheduling Lab v2"
    assert prog_resp.json()["completed_at"] is None

    done_resp = client.patch(
        f"/api/planner/tasks/{task['id']}",
        json={"status": "Completed"},
    )
    assert done_resp.status_code == 200
    assert done_resp.json()["status"] == "Completed"
    assert done_resp.json()["urgency"] == "completed"
    assert done_resp.json()["completed_at"] is not None

    reopen_resp = client.patch(
        f"/api/planner/tasks/{task['id']}",
        json={"status": "Pending"},
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["status"] == "Pending"
    assert reopen_resp.json()["completed_at"] is None

    # Verify persistence across a new DB session
    with session_factory() as db:
        stored = db.scalar(
            select(AcademicTask).where(AcademicTask.id == task["id"])
        )
        assert stored is not None
        assert stored.title == "CPU Scheduling Lab v2"
        assert stored.status == "Pending"

    # Delete task
    del_resp = client.delete(f"/api/planner/tasks/{task['id']}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/planner/tasks/{task['id']}").status_code == 404


def test_validation_and_missing_resources(planner_env):
    client, _ = planner_env
    subj = _create_subject(client, "DBMS")
    today = _today_utc().isoformat()

    # Invalid subject ID on create
    bad_subj = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": "non-existent-id",
            "title": "Ghost Task",
            "task_type": "Assignment",
            "due_date": today,
        },
    )
    assert bad_subj.status_code == 404

    # Invalid subject ID on subject-scoped create/list
    assert client.get("/api/subjects/missing-id/tasks").status_code == 404
    assert (
        client.post(
            "/api/subjects/missing-id/tasks",
            json={"title": "Test", "task_type": "Test", "due_date": today},
        ).status_code
        == 404
    )

    # Blank title
    assert (
        client.post(
            "/api/planner/tasks",
            json={
                "subject_id": subj["id"],
                "title": "   ",
                "task_type": "Assignment",
                "due_date": today,
            },
        ).status_code
        == 422
    )

    # Invalid due_time format
    assert (
        client.post(
            "/api/planner/tasks",
            json={
                "subject_id": subj["id"],
                "title": "Quiz",
                "task_type": "Test",
                "due_date": today,
                "due_time": "25:99",
            },
        ).status_code
        == 422
    )

    # Invalid task_type / status / priority
    for field, value in [
        ("task_type", "Lecture"),
        ("status", "Archived"),
        ("priority", "Urgent"),
    ]:
        payload = {
            "subject_id": subj["id"],
            "title": "Valid",
            "task_type": "Assignment",
            "due_date": today,
            "status": "Pending",
            "priority": "Medium",
        }
        payload[field] = value
        assert client.post("/api/planner/tasks", json=payload).status_code == 422

    # Invalid date range on list
    later = (_today_utc() + timedelta(days=5)).isoformat()
    earlier = (_today_utc() + timedelta(days=1)).isoformat()
    assert (
        client.get(
            f"/api/planner/tasks?due_from={later}&due_to={earlier}"
        ).status_code
        == 422
    )

    # Missing task ID
    assert client.get("/api/planner/tasks/missing").status_code == 404
    assert (
        client.patch("/api/planner/tasks/missing", json={"title": "Nope"}).status_code
        == 404
    )
    assert client.delete("/api/planner/tasks/missing").status_code == 404


def test_filters_sorting_upcoming_overdue_and_summary(planner_env):
    client, _ = planner_env
    os_subj = _create_subject(client, "Operating Systems")
    cn_subj = _create_subject(client, "Computer Networks")
    today = _today_utc()

    overdue_task = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": os_subj["id"],
            "title": "Overdue Report",
            "task_type": "Assignment",
            "due_date": (today - timedelta(days=2)).isoformat(),
            "priority": "High",
            "status": "Pending",
        },
    ).json()
    due_today_task = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": os_subj["id"],
            "title": "Today Quiz",
            "task_type": "Test",
            "due_date": today.isoformat(),
            "due_time": "14:00",
            "priority": "High",
            "status": "In Progress",
        },
    ).json()
    approaching_task = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": cn_subj["id"],
            "title": "Socket Project",
            "task_type": "Project",
            "due_date": (today + timedelta(days=3)).isoformat(),
            "priority": "Medium",
            "status": "Pending",
        },
    ).json()
    later_task = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": cn_subj["id"],
            "title": "Final Exam",
            "task_type": "Exam",
            "due_date": (today + timedelta(days=20)).isoformat(),
            "priority": "High",
            "status": "Pending",
        },
    ).json()
    done_task = client.post(
        "/api/planner/tasks",
        json={
            "subject_id": os_subj["id"],
            "title": "Old Homework",
            "task_type": "Assignment",
            "due_date": (today - timedelta(days=5)).isoformat(),
            "priority": "Low",
            "status": "Completed",
        },
    ).json()

    # Urgency classification
    assert overdue_task["urgency"] == "overdue"
    assert due_today_task["urgency"] == "due_today"
    assert approaching_task["urgency"] == "approaching"
    assert later_task["urgency"] == "upcoming"
    assert done_task["urgency"] == "completed"

    # Sorting by due_date ascending
    all_tasks = client.get("/api/planner/tasks").json()
    assert [t["id"] for t in all_tasks] == [
        done_task["id"],
        overdue_task["id"],
        due_today_task["id"],
        approaching_task["id"],
        later_task["id"],
    ]

    # Filters
    by_subj = client.get(f"/api/planner/tasks?subject_id={cn_subj['id']}").json()
    assert {t["id"] for t in by_subj} == {approaching_task["id"], later_task["id"]}

    by_type = client.get("/api/planner/tasks?task_type=Assignment").json()
    assert {t["id"] for t in by_type} == {overdue_task["id"], done_task["id"]}

    by_status = client.get("/api/planner/tasks?status=In Progress").json()
    assert [t["id"] for t in by_status] == [due_today_task["id"]]

    by_priority = client.get("/api/planner/tasks?priority=High").json()
    assert {t["id"] for t in by_priority} == {
        overdue_task["id"],
        due_today_task["id"],
        later_task["id"],
    }

    by_range = client.get(
        f"/api/planner/tasks?due_from={today.isoformat()}&due_to={(today + timedelta(days=5)).isoformat()}"
    ).json()
    assert {t["id"] for t in by_range} == {
        due_today_task["id"],
        approaching_task["id"],
    }

    # Upcoming (14 days default) excludes overdue, completed, and >14 days
    upcoming = client.get("/api/planner/tasks/upcoming").json()
    assert [t["id"] for t in upcoming] == [
        due_today_task["id"],
        approaching_task["id"],
    ]

    # Overdue excludes completed
    overdue = client.get("/api/planner/tasks/overdue").json()
    assert [t["id"] for t in overdue] == [overdue_task["id"]]

    # Summary
    summary = client.get("/api/planner/summary?next_limit=2").json()
    assert summary["total_active"] == 4
    assert summary["upcoming_count"] == 3
    assert summary["approaching_count"] == 2  # today + 3 days
    assert summary["overdue_count"] == 1
    assert summary["completed_count"] == 1
    assert [t["id"] for t in summary["next_upcoming"]] == [
        due_today_task["id"],
        approaching_task["id"],
    ]


def test_subject_cascade_delete_removes_tasks(planner_env):
    client, session_factory = planner_env
    subj = _create_subject(client, "Algorithms")
    created = client.post(
        f"/api/subjects/{subj['id']}/tasks",
        json={
            "title": "DP Problem Set",
            "task_type": "Assignment",
            "due_date": (_today_utc() + timedelta(days=4)).isoformat(),
        },
    ).json()

    del_resp = client.delete(f"/api/subjects/{subj['id']}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/planner/tasks/{created['id']}").status_code == 404

    with session_factory() as db:
        remaining = db.scalars(select(AcademicTask)).all()
        assert remaining == []


def test_classify_urgency_unit():
    ref = date(2026, 6, 15)
    base = dict(subject_id="s1", title="t", task_type="Assignment", priority="Medium")
    assert classify_urgency(AcademicTask(**base, due_date=date(2026, 6, 14), status="Completed"), ref) == "completed"
    assert classify_urgency(AcademicTask(**base, due_date=date(2026, 6, 14), status="Pending"), ref) == "overdue"
    assert classify_urgency(AcademicTask(**base, due_date=date(2026, 6, 15), status="Pending"), ref) == "due_today"
    assert classify_urgency(AcademicTask(**base, due_date=date(2026, 6, 18), status="Pending"), ref) == "approaching"
    assert classify_urgency(AcademicTask(**base, due_date=date(2026, 6, 19), status="Pending"), ref) == "upcoming"
