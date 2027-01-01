import subprocess


def _git(repo, *args):
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repo(tmp_path, *, extra=False, single_arch=False, broken=False):
    repo = tmp_path / "target"
    names = ["a", "b"]
    if extra:
        names.extend(["c", "d"])
    for name in names:
        mdu = repo / "Database" / name
        source = mdu / "1.0.0" / "24.03-lts-sp4"
        source.mkdir(parents=True)
        (source / "Dockerfile").write_text(
            "FROM openeuler/openeuler:24.03-lts-sp4\n"
        )
        arch_line = "  arch: x86_64\n" if single_arch and name == "c" else ""
        (mdu / "meta.yml").write_text(
            "1.0.0-oe2403sp4:\n"
            "  path: 1.0.0/24.03-lts-sp4/Dockerfile\n"
            + arch_line
        )
    listing = "images:\n" + "".join(f"  {name}: {name}\n" for name in names)
    if broken:
        (repo / "Database" / "broken").mkdir()
        listing += "  broken: broken\n"
    (repo / "Database" / "image-list.yml").write_text(listing)
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "fixture")
    return repo


def _request(repo):
    from scripts.lib.oe_upgrade_contract import UpgradeRequest

    return UpgradeRequest.create(
        tracking_issue_number=19,
        oe_version="26.03-lts",
        scope=("Database",),
        base_sha=_git(repo, "rev-parse", "HEAD"),
    )


class Client:
    def __init__(self):
        self.comments = []
        self.pulls = []
        self.comment_writes = 0

    def list_issue_comments(self, **_):
        return list(self.comments)

    def create_issue_comment(self, **_):
        self.comment_writes += 1
        raise AssertionError("dispatcher must not write Issue comments")

    def list_pull_requests(self, **_):
        return list(self.pulls)


def test_dispatcher_dispatches_task_list_without_issue_writes_and_skips_single_arch(
    tmp_path,
):
    from scripts.lib.oe_upgrade_dispatcher import dispatch_pending_tasks
    from scripts.lib.oe_upgrade_planner import plan_upgrade

    repo = _repo(tmp_path, single_arch=True, broken=True)
    request = _request(repo)
    all_tasks = {task.mdu_path: task for task in plan_upgrade(repo, request).tasks}
    client = Client()
    dispatched = []

    result = dispatch_pending_tasks(
        client=client,
        target_repo="openeuler/openeuler-docker-images",
        workspace=repo,
        request=request,
        trusted_author="oe-bot",
        runs=(),
        dispatch=lambda **kwargs: dispatched.append(kwargs),
        max_dispatch=2,
        skip_single_arch=True,
    )

    assert result.action == "dispatched"
    assert [task.mdu_path for task in result.plan.tasks] == [
        "Database/a",
        "Database/b",
    ]
    assert [item["task"].mdu_path for item in dispatched] == [
        "Database/a",
        "Database/b",
    ]
    assert all(item["issue_number"] == 19 for item in dispatched)
    assert result.plan.planning_failures
    assert client.comment_writes == 0


def test_dispatcher_skips_running_failed_open_pr_and_planning_failures(tmp_path):
    from scripts.lib.oe_upgrade_activity import task_marker
    from scripts.lib.oe_upgrade_advance import RunView
    from scripts.lib.oe_upgrade_dispatcher import dispatch_pending_tasks
    from scripts.lib.oe_upgrade_planner import plan_upgrade

    repo = _repo(tmp_path, extra=True, broken=True)
    request = _request(repo)
    tasks = {
        task.mdu_path: task
        for task in plan_upgrade(repo, request).tasks
    }
    client = Client()
    client.comments.append(
        {
            "body": (
                "- 失败原因：构建失败\n\n"
                f"<!-- oe-upgrade-failure:{request.request_key}:{tasks['Database/b'].task_key} -->\n"
                "<!-- oe-upgrade-reason:build -->"
            ),
            "user": {"login": "oe-bot"},
        }
    )
    client.pulls.append(
        {
            "number": 5,
            "url": "https://gitcode.com/openeuler/openeuler-docker-images/pulls/5",
            "title": "upgrade",
            "body": task_marker(tasks["Database/c"].task_key),
            "head": tasks["Database/c"].branch,
            "base": "master",
            "state": "open",
            "merged": False,
        }
    )
    dispatched = []

    result = dispatch_pending_tasks(
        client=client,
        target_repo="openeuler/openeuler-docker-images",
        workspace=repo,
        request=request,
        trusted_author="oe-bot",
        runs=(
            RunView(
                run_id="22",
                task_key=tasks["Database/a"].task_key,
                status="in_progress",
                conclusion="",
                url="https://github.example/actions/runs/22",
            ),
        ),
        dispatch=lambda **kwargs: dispatched.append(kwargs),
        max_dispatch=5,
        skip_single_arch=True,
    )

    assert [item["task"].mdu_path for item in dispatched] == ["Database/d"]
    assert client.comment_writes == 0


def test_dispatcher_fills_only_free_running_slots(tmp_path):
    from scripts.lib.oe_upgrade_advance import RunView
    from scripts.lib.oe_upgrade_dispatcher import dispatch_pending_tasks
    from scripts.lib.oe_upgrade_planner import plan_upgrade

    repo = _repo(tmp_path, extra=True)
    request = _request(repo)
    tasks = {task.mdu_path: task for task in plan_upgrade(repo, request).tasks}
    client = Client()
    dispatched = []

    result = dispatch_pending_tasks(
        client=client,
        target_repo="openeuler/openeuler-docker-images",
        workspace=repo,
        request=request,
        trusted_author="oe-bot",
        runs=(
            RunView(
                run_id="22",
                task_key=tasks["Database/a"].task_key,
                status="in_progress",
                conclusion="",
                url="https://github.example/actions/runs/22",
            ),
            RunView(
                run_id="23",
                task_key=tasks["Database/b"].task_key,
                status="queued",
                conclusion="",
                url="https://github.example/actions/runs/23",
            ),
        ),
        dispatch=lambda **kwargs: dispatched.append(kwargs),
        max_dispatch=5,
        max_running=3,
    )

    assert result.active_running == 2
    assert [item["task"].mdu_path for item in dispatched] == ["Database/c"]
    assert [task.mdu_path for task in result.dispatched] == ["Database/c"]


def test_dispatcher_stops_when_running_cap_is_reached(tmp_path):
    from scripts.lib.oe_upgrade_advance import RunView
    from scripts.lib.oe_upgrade_dispatcher import dispatch_pending_tasks
    from scripts.lib.oe_upgrade_planner import plan_upgrade

    repo = _repo(tmp_path)
    request = _request(repo)
    tasks = {task.mdu_path: task for task in plan_upgrade(repo, request).tasks}
    client = Client()
    dispatched = []

    result = dispatch_pending_tasks(
        client=client,
        target_repo="openeuler/openeuler-docker-images",
        workspace=repo,
        request=request,
        trusted_author="oe-bot",
        runs=(
            RunView(
                run_id="22",
                task_key=tasks["Database/a"].task_key,
                status="in_progress",
                conclusion="",
                url="https://github.example/actions/runs/22",
            ),
            RunView(
                run_id="23",
                task_key=tasks["Database/b"].task_key,
                status="in_progress",
                conclusion="",
                url="https://github.example/actions/runs/23",
            ),
        ),
        dispatch=lambda **kwargs: dispatched.append(kwargs),
        max_dispatch=5,
        max_running=2,
    )

    assert dispatched == []
    assert result.action == "capacity-full"
    assert result.active_running == 2


def test_dispatcher_returns_noop_when_nothing_is_pending(tmp_path):
    from scripts.lib.oe_upgrade_dispatcher import dispatch_pending_tasks

    repo = _repo(tmp_path)
    request = _request(repo)
    client = Client()
    dispatched = []
    for name in ("a", "b"):
        target = repo / "Database" / name / "1.0.0" / "26.03-lts"
        target.mkdir(parents=True)
        (target / "Dockerfile").write_text(
            "FROM openeuler/openeuler:26.03-lts\n"
        )
        meta = repo / "Database" / name / "meta.yml"
        meta.write_text(
            meta.read_text()
            + "1.0.0-oe2603lts:\n"
            "  path: 1.0.0/26.03-lts/Dockerfile\n"
        )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "already upgraded")

    result = dispatch_pending_tasks(
        client=client,
        target_repo="openeuler/openeuler-docker-images",
        workspace=repo,
        request=request,
        trusted_author="oe-bot",
        runs=(),
        dispatch=lambda **kwargs: dispatched.append(kwargs),
        max_dispatch=2,
    )

    assert dispatched == []
    assert result.dispatched == ()
    assert result.action == "finalize"
    assert client.comment_writes == 0
