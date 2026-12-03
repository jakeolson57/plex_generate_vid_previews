"""Warn when the web database is not on a mounted volume."""

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

import pytest

from plex_generate_previews.web import main
from plex_generate_previews.web.storage_check import (
    db_storage_warning,
    parse_mount_points,
)

# Trimmed from a real container: overlay root, the Plex config mounted at
# /config/plex (but NOT /config itself), and a data volume at /app/data.
MOUNTINFO = """\
600 500 0:52 / / rw,relatime master:1 - overlay overlay rw,lowerdir=/x
601 600 0:55 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw
610 600 8:1 /appdata/Plex-Media-Server /config/plex rw,relatime - xfs /dev/md1 rw
611 600 8:1 /appdata/plex-previews/data /app/data rw,relatime - xfs /dev/md1 rw
612 600 8:1 /media /media ro,relatime - xfs /dev/md1 rw
613 600 8:1 /etc/hosts /etc/hosts rw,relatime - xfs /dev/md1 rw
614 600 8:1 /my\\040stuff /mnt/my\\040stuff rw,relatime - xfs /dev/md1 rw
"""


@pytest.fixture
def mountinfo(tmp_path):
    path = tmp_path / "mountinfo"
    path.write_text(MOUNTINFO)
    return str(path)


def test_parse_mount_points_unescapes_spaces():
    points = parse_mount_points(MOUNTINFO.splitlines())
    assert "/config/plex" in points
    assert "/mnt/my stuff" in points


def test_db_outside_any_volume_warns(mountinfo):
    # The Unraid misconfiguration: only /config/plex is mounted, so
    # /config/plex_previews.db sits in the container layer.
    warning = db_storage_warning(
        "/config/plex_previews.db", mountinfo, in_container=True
    )
    assert warning is not None
    assert "/config/plex_previews.db" in warning


def test_db_on_volume_does_not_warn(mountinfo):
    assert (
        db_storage_warning("/app/data/plex_previews.db", mountinfo, in_container=True)
        is None
    )


def test_volume_name_prefix_is_not_a_match(mountinfo):
    # /app/database is not inside the /app/data mount.
    assert (
        db_storage_warning("/app/database/x.db", mountinfo, in_container=True)
        is not None
    )


def test_path_with_spaces_on_volume_does_not_warn(mountinfo):
    assert (
        db_storage_warning("/mnt/my stuff/x.db", mountinfo, in_container=True)
        is None
    )


def test_no_warning_outside_container(mountinfo):
    assert (
        db_storage_warning("/config/plex_previews.db", mountinfo, in_container=False)
        is None
    )


def test_no_warning_when_mountinfo_unreadable(tmp_path):
    missing = str(tmp_path / "nope")
    assert (
        db_storage_warning("/config/plex_previews.db", missing, in_container=True)
        is None
    )


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        main.app.dependency_overrides[main.get_session] = lambda: session
        test_client = TestClient(main.app)
        test_client.cookies.set("token", main.create_token("admin"))
        yield test_client
    main.app.dependency_overrides.clear()
    main.templates.env.globals.pop("db_storage_warning", None)
    engine.dispose()


def test_banner_shown_on_pages_when_warning_set(client):
    main.templates.env.globals["db_storage_warning"] = "DB is not persistent"
    response = client.get("/settings")
    assert response.status_code == 200
    assert "storage-warning" in response.text
    assert "DB is not persistent" in response.text


def test_no_banner_without_warning(client):
    main.templates.env.globals["db_storage_warning"] = None
    response = client.get("/settings")
    assert response.status_code == 200
    assert "storage-warning" not in response.text
