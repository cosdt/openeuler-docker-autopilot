import os
import re
import subprocess
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "create_new_images.yml"
ISSUE_TEST_PATH = ROOT / ".github" / "workflows" / "issue_contract_test.yml"
ROUND_PATH = ROOT / ".github" / "workflows" / "_create_new_image_rounds.yml"
ROUNDS = ("round-1", "round-2", "round-3", "round-4")
ARCHITECTURE_JOBS = ("x86_64", "aarch64")
ACTIONLINT_CONFIG = ROOT / ".github" / "actionlint.yaml"
ACTIONS_DIR = ROOT / ".github" / "actions"
PHASE1_ACTIONS = (
    "phase1-setup",
    "phase1-replay",
    "phase1-emit-patch",
)


def _workflow(path=None):
    data = yaml.safe_load((path or WORKFLOW_PATH).read_text())
    assert isinstance(data, dict)
    return data


def _action_path(name):
    return ACTIONS_DIR / name / "action.yml"


def _action(name):
    data = yaml.safe_load(_action_path(name).read_text())
    assert isinstance(data, dict)
    return data


def _action_text(name):
    return _action_path(name).read_text()


def _trigger(data):
    return data.get("on", data.get(True))


def _job_text(job):
    # Unwrapped: line folding would split the phrases these tests match on.
    return yaml.safe_dump(job, sort_keys=True, width=10**6)


def _squash(value):
    return " ".join(str(value).split())


def test_phase1_is_manual_only_with_explicit_operations():
    trigger = _trigger(_workflow())

    assert set(trigger) == {"workflow_dispatch"}
    operation = trigger["workflow_dispatch"]["inputs"]["operation"]
    assert operation["type"] == "choice"
    assert operation["default"] == "validate_only"
    # Diagnostic operations live on their own entries, so the production
    # dropdown only offers what an operator should reach for.
    assert operation["options"] == [
        "validate_only",
        "scenario_one",
        "resume",
        "fork_pr",
    ]
    inputs = trigger["workflow_dispatch"]["inputs"]
    assert "validated_run_id" in inputs
    assert "source_run_id" in inputs
    assert "resume_from" in inputs
    for name in (
        "x64_runner_labels",
        "arm64_runner_labels",
        "neutral_runner_labels",
    ):
        assert name in inputs
        assert inputs[name]["required"] is False
    assert len(inputs) <= 13


def test_prepare_job_leaves_time_for_the_bounded_adversarial_path():
    assert _workflow()["jobs"]["prepare"]["timeout-minutes"] == 720


def test_prepare_detects_aarch64_patch_in_the_generated_candidate():
    prepare = _workflow()["jobs"]["prepare"]
    assert prepare["outputs"]["upstream_unsupported"] == (
        "${{ steps.upstream-arm.outputs.unsupported }}"
    )
    text = _job_text(prepare["steps"])
    assert "Detect upstream ARM source patch" in text
    assert "aarch64.patch" in text
    assert "phase1-target/${patch_path}" in text
    # TaskSpec 统一写在 phase1-prepare 下；读错路径会让本步骤直接失败。
    step = next(
        step
        for step in prepare["steps"]
        if step["name"] == "Detect upstream ARM source patch"
    )
    assert "${RUNNER_TEMP}/phase1-prepare/task-spec.json" in step["run"]
    assert "${RUNNER_TEMP}/task-spec.json" not in step["run"]


def test_round_decision_job_outlives_the_two_hour_fixer():
    jobs = _workflow(ROUND_PATH)["jobs"]

    assert jobs["decide"]["timeout-minutes"] == 360


def test_scenario_one_runs_full_validation_chain_and_delivers_same_run():
    jobs = _workflow()["jobs"]

    assert "scenario_one" in jobs["prepare"]["if"]
    # A converged output is not enough: the combined round must have completed
    # successfully, including publishing its decision evidence.
    package_condition = jobs["package-candidate"]["if"]
    for name in ROUNDS:
        assert f"needs.{name}.result == 'success'" in package_condition
        assert f"needs.{name}.outputs.converged == 'true'" in package_condition

    delivery = jobs["deliver-fork-pr"]
    delivery_text = _job_text(delivery)
    assert delivery["needs"] == [
        "package-candidate",
        "release-x86-builders",
        "release-arm-builders",
    ]
    assert "always()" in delivery["if"]
    assert "inputs.operation == 'scenario_one'" in delivery["if"]
    assert "needs.package-candidate.result == 'success'" in delivery["if"]
    assert "needs.release-x86-builders.result" not in delivery["if"]
    assert "needs.release-arm-builders.result" not in delivery["if"]
    assert "inputs.operation == 'fork_pr'" in delivery["if"]
    assert "github.run_id" in delivery_text

    prepare_steps = {step["name"]: step for step in jobs["prepare"]["steps"]}
    assert (
        "scenario_one"
        in prepare_steps["Generate candidate via agent"]["if"]
    )
    # Rounds are operation-agnostic: they validate whatever prepare staged.
    assert jobs["round-1"]["with"]["operation"] == "${{ inputs.operation }}"


def test_scenario_one_rejects_an_existing_application_before_agent():
    steps = _workflow()["jobs"]["prepare"]["steps"]
    step_names = [step["name"] for step in steps]
    precheck = next(
        step for step in steps if step["name"] == "Check scenario one target"
    )

    assert precheck["if"] == "${{ inputs.operation == 'scenario_one' }}"
    assert "continue-on-error" not in precheck
    assert "target-new-image-precheck" in precheck["run"]
    assert '--workspace "${RUNNER_TEMP}/phase1-target"' in precheck["run"]
    assert (
        '--task-spec "${RUNNER_TEMP}/phase1-prepare/task-spec.json"'
        in precheck["run"]
    )
    assert '--base-sha "${{ steps.base.outputs.sha }}"' in precheck["run"]
    assert (
        '--report-dir "${RUNNER_TEMP}/phase1-prepare/generation-reports"'
        in precheck["run"]
    )
    assert "inputs.app" not in precheck["run"]
    assert "inputs.domain" not in precheck["run"]
    assert step_names.index("Record target base commit") < step_names.index(
        "Check scenario one target"
    )
    assert step_names.index("Check scenario one target") < step_names.index(
        "Generate candidate via agent"
    )


def test_validation_rounds_group_build_test_and_fix_jobs():
    jobs = _workflow()["jobs"]

    for index, job_id in enumerate(ROUNDS, start=1):
        assert jobs[job_id]["name"] == f"Round {index}: validate and fix"

    round_workflow = _workflow(ROUND_PATH)
    assert round_workflow["name"] == "Phase 1 - Build, test and fix candidate"
    assert set(round_workflow["jobs"]) == {"x86_64", "aarch64", "decide"}
    assert round_workflow["jobs"]["x86_64"]["name"] == "Validate (x86_64)"
    assert round_workflow["jobs"]["aarch64"]["name"] == "Validate (aarch64)"
    decide = round_workflow["jobs"]["decide"]
    assert decide["name"] == (
        "Decide round outcome"
    )
    assert decide["needs"] == ["x86_64", "aarch64"]
    assert "always()" in decide["if"]


def test_issue_trigger_reuses_scenario_one_and_finalizes_the_source_issue():
    data = _workflow()
    inputs = _trigger(_workflow())["workflow_dispatch"]["inputs"]
    jobs = data["jobs"]

    assert "Issue number" in inputs["source_run_id"]["description"]

    delivery = jobs["deliver-fork-pr"]
    assert delivery["outputs"]["pr_url"] == (
        "${{ steps.delivery.outputs.pr_url }}"
    )

    finalizer = jobs["finalize-trigger-issue"]
    assert "always()" in finalizer["if"]
    assert "scenario_one" in finalizer["if"]
    assert "startsWith(inputs.source_run_id, 'issue:')" in finalizer["if"]
    assert "deliver-fork-pr" in finalizer["needs"]
    text = _job_text(finalizer)
    assert "issue-finalize" in text
    assert '${SOURCE_ISSUE#issue:}' in text
    assert "needs.deliver-fork-pr.outputs.pr_url" in text
    assert "GITCODE_TOKEN" in text
    for name in ROUNDS:
        assert f"needs.{name}.result == 'success'" in text
        assert f"needs.{name}.outputs.terminal_status" in text
    assert "needs-human-review" in text
    assert "phase1-needs-human-${{ github.run_id }}" in text
    assert "--failure-evidence-dir" in text
    delivery_step = next(
        step
        for step in delivery["steps"]
        if step["name"] == "Promote candidate and create fork PR"
    )
    assert delivery_step["env"]["SOURCE_RUN_ID"] == (
        "${{ inputs.source_run_id }}"
    )
    assert delivery_step["env"]["GITCODE_USERNAME"] == (
        "${{ vars.GITCODE_BOT_USERNAME }}"
    )
    assert "GITCODE_BOT_USERNAME repository variable is required" in (
        delivery_step["run"]
    )
    assert '--gitcode-username "${GITCODE_USERNAME}"' in (
        delivery_step["run"]
    )
    assert "--gitcode-username m0_46560176" not in delivery_step["run"]
    assert "--source-issue-number" in delivery_step["run"]
    assert 'case "${SOURCE_RUN_ID}"' in delivery_step["run"]
    assert "case \"${{ inputs.source_run_id }}\"" not in delivery_step["run"]


def test_prepare_failure_uses_generation_evidence_for_human_review():
    finalizer = _workflow()["jobs"]["finalize-trigger-issue"]
    steps = {step["name"]: step for step in finalizer["steps"]}

    download = steps["Download prepare failure evidence"]
    assert "needs.prepare.result == 'failure'" in download["if"]
    assert download["continue-on-error"] is True
    assert download["with"]["name"] == (
        "phase1-generation-${{ github.run_id }}"
    )
    assert download["with"]["path"] == "${{ runner.temp }}/needs-human"

    report = steps["Report scenario result to source Issue"]
    assert report["if"] == "${{ always() }}"
    assert "needs.deliver-fork-pr.result == 'success'" in report["env"]["OUTCOME"]
    assert "'failure'" in report["env"]["OUTCOME"]
    assert "needs-human-review" not in report["env"]["OUTCOME"]
    assert "--failure-evidence-dir" in report["run"]
    collect = steps["Collect failed job logs"]
    assert "collect_failed_logs.py" in collect["run"]
    assert "failure-log.md" in collect["run"]
    assert 'failure_summary="$(cat "${RUNNER_TEMP}/failure-log.md")"' in report["run"]


def test_repair_budget_terminal_is_preserved_without_emitting_round_five():
    workflow = _workflow(ROUND_PATH)
    call = _trigger(workflow)["workflow_call"]
    job = workflow["jobs"]["decide"]
    steps = {step["name"]: step for step in job["steps"]}

    assert "terminal_status" in call["outputs"]
    assert job["outputs"]["terminal_status"] == (
        "${{ steps.judge.outputs.terminal_status }}"
    )
    emit_condition = steps["Emit next round candidate"]["if"]
    assert "terminal_status == ''" in emit_condition
    terminal_emit = steps["Emit terminal candidate"]
    assert "terminal_status != ''" in terminal_emit["if"]
    assert terminal_emit["with"]["output-dir"].endswith(
        "/phase1-terminal-candidate"
    )
    generation = steps["Download terminal generation evidence"]
    assert "terminal_status != ''" in generation["if"]
    assert generation["with"]["name"] == (
        "phase1-generation-${{ github.run_id }}"
    )
    for round_number in (1, 2, 3):
        previous = steps[
            f"Download round {round_number} decision evidence"
        ]
        assert "terminal_status != ''" in previous["if"]
        assert f"inputs.round > {round_number}" in previous["if"]
        assert previous["with"]["name"] == (
            f"phase1-decide{round_number}-${{{{ github.run_id }}}}"
        )
        assert previous["with"]["path"].endswith(
            f"/phase1-terminal/decisions/round{round_number}"
        )
    assert "phase1-terminal-candidate/changes.patch" in steps[
        "Collect terminal evidence"
    ]["run"]
    assert "phase1-terminal-generation/generation-reports" in steps[
        "Collect terminal evidence"
    ]["run"]
    terminal_upload = steps["Upload needs-human-review evidence"]
    assert "needs-human-review" in terminal_upload["if"]
    assert terminal_upload["with"]["name"] == (
        "phase1-needs-human-${{ github.run_id }}"
    )
    hard_stop_upload = steps["Upload hard-stop evidence"]
    assert "hard-stop" in hard_stop_upload["if"]
    assert hard_stop_upload["with"]["name"] == (
        "phase1-hard-stop-${{ github.run_id }}"
    )
    names = list(steps)
    assert names.index("Fail hard-stop decision") > names.index(
        "Upload hard-stop evidence"
    )
    hard_stop_failure = steps["Fail hard-stop decision"]
    assert "hard-stop" in hard_stop_failure["if"]
    assert "exit 1" in hard_stop_failure["run"]


def test_round_decision_artifact_is_strict_and_merge_safe():
    workflow = _workflow(ROUND_PATH)
    steps = {
        step["name"]: step
        for step in workflow["jobs"]["decide"]["steps"]
    }

    upload = steps["Upload round decision evidence"]
    assert "always()" in upload["if"]
    assert upload["with"]["if-no-files-found"] == "error"

    package_steps = {
        step["name"]: step
        for step in _workflow()["jobs"]["package-candidate"]["steps"]
    }
    download = package_steps["Download round decision evidence"]
    assert download["with"]["pattern"].lstrip().startswith("phase1-decide*")
    assert download["with"]["merge-multiple"] is True


def test_workflows_do_not_use_github_hosted_ubuntu_runners():
    hosted_runner = "runs-on: ubuntu" + "-latest"
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        if hosted_runner in path.read_text()
    ]

    assert offenders == []


def test_phase1_task_defaults_are_the_confirmed_kvrocks_contract():
    inputs = _trigger(_workflow())["workflow_dispatch"]["inputs"]

    assert inputs["app"]["default"] == "kvrocks"
    assert inputs["version"]["default"] == "2.16.0"
    assert inputs["os_version"]["default"] == "24.03-lts-sp4"
    assert inputs["domain"]["default"] == "Database"
    assert inputs["source_url"]["default"] == (
        "https://github.com/apache/kvrocks/tree/v2.16.0"
    )



def _assert_architecture_labels(job, arch):
    text = _squash(job["runs-on"])
    assert f"fromJSON(inputs.{arch}_runner_labels" in text
    assert f"SCENARIO_ONE_{arch.upper()}_RUNNER_LABELS" in text
    assert "oe-image-" not in text


def test_native_jobs_use_exact_self_hosted_labels_and_no_emulation_actions():
    jobs = _workflow()["jobs"]
    round_jobs = _workflow(ROUND_PATH)["jobs"]

    for name in (
        "prepare",
        "release-x86-builders",
    ):
        _assert_architecture_labels(jobs[name], "x64")
    for name in (
        "replay-aarch64",
        "release-arm-builders",
    ):
        _assert_architecture_labels(jobs[name], "arm64")
    for name in (
        "seed-resume",
        "package-candidate",
        "deliver-fork-pr",
        "finalize-trigger-issue",
        "register-upgrade-manifest",
    ):
        _assert_architecture_labels(jobs[name], "neutral")
    assert _workflow(ISSUE_TEST_PATH)["jobs"]["issue-contract-test"][
        "runs-on"
    ] == ["self-hosted", "Linux", "X64", "oe-image-x86"]
    assert _squash(round_jobs["x86_64"]["runs-on"]) == (
        "${{ fromJSON(inputs.x64_runner_labels) }}"
    )
    assert _squash(round_jobs["aarch64"]["runs-on"]) == (
        "${{ fromJSON(inputs.arm64_runner_labels) }}"
    )
    assert _squash(round_jobs["decide"]["runs-on"]) == (
        "${{ fromJSON(inputs.neutral_runner_labels) }}"
    )

    for path in (WORKFLOW_PATH, ROUND_PATH):
        text = path.read_text()
        assert "docker/setup-qemu-action" not in text
        assert "docker/setup-buildx-action" not in text



def test_every_round_validates_one_candidate_on_both_architectures():
    jobs = _workflow()["jobs"]
    round_workflow = _workflow(ROUND_PATH)

    assert jobs["round-1"]["needs"] == [
        "prepare",
        "seed-resume",
        "replay-aarch64",
    ]
    for index, name in enumerate(ROUNDS):
        round_call = jobs[name]
        assert round_call["uses"] == "./.github/workflows/_create_new_image_rounds.yml"
        assert round_call["with"]["round"] == str(index + 1)
        assert round_call["with"]["max_rounds"] == "3"
        # GitHub expressions have no arithmetic, so the next round is explicit.
        assert round_call["with"]["next_round"] == str(index + 2)
        for label_input in (
            "x64_runner_labels",
            "arm64_runner_labels",
            "neutral_runner_labels",
        ):
            assert f"inputs.{label_input}" in _squash(
                round_call["with"][label_input]
            )
            assert f"SCENARIO_ONE_{label_input.split('_')[0].upper()}_RUNNER_LABELS" in (
                _squash(round_call["with"][label_input])
            )

    decide = round_workflow["jobs"]["decide"]
    assert decide["needs"] == ["x86_64", "aarch64"]
    assert "always()" in decide["if"]
    call_outputs = _trigger(round_workflow)["workflow_call"]["outputs"]
    assert call_outputs["converged"]["value"] == (
        "${{ jobs.decide.outputs.converged }}"
    )
    assert call_outputs["terminal_status"]["value"] == (
        "${{ jobs.decide.outputs.terminal_status }}"
    )


def test_reusable_round_reserves_dynamic_architecture_and_task_interfaces():
    jobs = _workflow()["jobs"]
    round_workflow = _workflow(ROUND_PATH)
    inputs = _trigger(round_workflow)["workflow_call"]["inputs"]

    assert inputs["architectures"]["default"] == '["x86_64","aarch64"]'
    assert inputs["task_key"]["default"] == "single"
    assert inputs["x64_runner_labels"]["default"] == (
        '["self-hosted","Linux","X64","oe-upgrade-x64"]'
    )
    assert inputs["arm64_runner_labels"]["default"] == (
        '["self-hosted","Linux","ARM64","oe-upgrade-arm64"]'
    )
    assert inputs["neutral_runner_labels"]["default"] == (
        '["self-hosted","Linux","oe-any"]'
    )
    assert "contains(fromJSON(inputs.architectures), 'x86_64')" in (
        round_workflow["jobs"]["x86_64"]["if"]
    )
    assert "contains(fromJSON(inputs.architectures), 'aarch64')" in (
        round_workflow["jobs"]["aarch64"]["if"]
    )
    text = ROUND_PATH.read_text()
    assert "${{ inputs.task_key }}" in text
    assert "--x86-report" in text
    assert "--arm-report" in text

    # A later round exists only because the previous one did not converge.
    for index, name in enumerate(ROUNDS[1:]):
        assert jobs[name]["needs"] == [ROUNDS[index], "seed-resume"]
        condition = jobs[name]["if"]
        assert f"needs.{ROUNDS[index]}.result == 'success'" in condition
        assert (
            f"needs.{ROUNDS[index]}.outputs.converged != 'true'"
            in condition
        )
        assert (
            f"needs.{ROUNDS[index]}.outputs.terminal_status == ''"
            in condition
        )

    workflow_text = WORKFLOW_PATH.read_text()
    assert "scripts/harness/run.py" not in workflow_text
    # The serial chain and its extra revalidation job are gone.
    assert "revalidate" not in workflow_text
    assert "phase1-native-repair" not in workflow_text



def test_resume_restarts_one_round_from_another_run_of_the_same_pipeline():
    jobs = _workflow()["jobs"]
    seed = jobs["seed-resume"]
    seed_text = _job_text(seed)

    assert seed["if"] == "${{ inputs.operation == 'resume' }}"
    assert "phase1-patch${{ inputs.resume_from }}-${{" in seed_text
    assert "run-id: ${{ inputs.source_run_id }}" in seed_text
    assert "github-token: ${{ github.token }}" in seed_text
    # Republished under this run so every round reads one uniform name.
    assert "phase1-patch${{ inputs.resume_from }}-${{ github.run_id }}" in (
        seed_text
    )
    # Packaging still needs the original generation reports. Resume must
    # republish them under this run just like it republishes the round patch.
    assert "phase1-generation-${{ inputs.source_run_id }}" in seed_text
    assert "phase1-generation-${{ github.run_id }}" in seed_text

    for index, name in enumerate(ROUNDS):
        condition = jobs[name]["if"]
        assert "needs.seed-resume.result == 'success'" in condition
        assert f"inputs.resume_from == '{index + 1}'" in condition

    package = jobs["package-candidate"]
    package_text = _job_text(package)
    immutable_upload = next(
        step
        for step in package["steps"]
        if step.get("name") == "Upload immutable candidate"
    )
    diagnostic_upload = next(
        step
        for step in package["steps"]
        if step.get("name") == "Upload resumed diagnostic candidate"
    )
    # One resume operation covers both restart points, so a single condition
    # decides promotability instead of one per restart point.
    assert immutable_upload["if"] == "${{ inputs.operation != 'resume' }}"
    assert diagnostic_upload["if"] == "${{ inputs.operation == 'resume' }}"
    assert "phase1-resume-candidate-" in _job_text(diagnostic_upload)
    assert "resume-provenance.json" in package_text
    assert '"promotable": false' in WORKFLOW_PATH.read_text()
    assert '"mode":"%s"' in WORKFLOW_PATH.read_text()


def test_resume_from_package_seeds_the_same_names_a_fresh_run_produces():
    jobs = _workflow()["jobs"]
    seed_text = _job_text(jobs["seed-resume"])
    package = jobs["package-candidate"]
    package_text = _job_text(package)

    # Packaging reads one uniform run ID because seed-resume republishes the
    # converged candidate and its decisions under this run first.
    assert "phase1-converged-${{ inputs.source_run_id }}" in seed_text
    assert "phase1-converged-${{ github.run_id }}" in seed_text
    assert "phase1-decide*-${{ inputs.source_run_id }}" in seed_text
    # Republished under a name the packaging glob already matches.
    assert "phase1-decideseed-${{ github.run_id }}" in seed_text

    # Every packaging download names this run, with no source-run branch.
    downloads = [
        step
        for step in package["steps"]
        if "download-artifact" in step.get("uses", "")
    ]
    assert downloads
    for step in downloads:
        assert "inputs.source_run_id" not in _job_text(step)
        assert "run-id" not in step["with"]
    assert "phase1-converged-${{ github.run_id }}" in package_text
    assert "phase1-decide*-${{ github.run_id }}" in package_text
    assert "inputs.resume_from == 'package'" in package["if"]
    assert "seed-resume" in package["needs"]


def test_resume_republishes_decisions_before_the_restarted_round():
    steps = {
        step["name"]: step
        for step in _workflow()["jobs"]["seed-resume"]["steps"]
    }
    cases = (
        (1, "inputs.resume_from != '1'"),
        (
            2,
            "inputs.resume_from == '3' || inputs.resume_from == '4'",
        ),
        (3, "inputs.resume_from == '4'"),
    )

    for round_number, condition in cases:
        download = steps[
            f"Download round {round_number} decision evidence"
        ]
        marker = steps[
            f"Record missing round {round_number} decision"
        ]
        upload = steps[
            f"Republish round {round_number} decision evidence"
        ]
        assert condition in download["if"]
        assert download["id"] == f"source_decision{round_number}"
        assert download["continue-on-error"] is True
        assert marker["if"] == download["if"]
        assert f"steps.source_decision{round_number}.outcome" in marker["run"]
        assert f"missing-source-decision-round{round_number}.json" in marker["run"]
        assert "inputs.source_run_id" in marker["run"]
        assert upload["if"] == download["if"]
        assert download["with"]["name"] == (
            f"phase1-decide{round_number}-${{{{ inputs.source_run_id }}}}"
        )
        assert download["with"]["run-id"] == "${{ inputs.source_run_id }}"
        assert upload["with"]["name"] == (
            f"phase1-decide{round_number}-${{{{ github.run_id }}}}"
        )


def test_artifact_producers_cover_each_package_input_mode():
    jobs = _workflow()["jobs"]
    prepare_text = _job_text(jobs["prepare"])
    replay_text = _job_text(jobs["replay-aarch64"])
    seed_text = _job_text(jobs["seed-resume"])
    package_text = _job_text(jobs["package-candidate"])

    # Fresh runs produce the generation evidence in prepare and the final
    # round-1 candidate in the arm replay job.
    assert "phase1-generation-${{ github.run_id }}" in prepare_text
    assert "phase1-patch1-${{ github.run_id }}" in replay_text
    # Round resume republishes both source inputs under the current run, so
    # all downstream consumers keep one stable artifact naming contract.
    assert "phase1-generation-${{ inputs.source_run_id }}" in seed_text
    assert "phase1-generation-${{ github.run_id }}" in seed_text
    assert "phase1-patch${{ inputs.resume_from }}-${{" in seed_text
    assert "phase1-patch${{ inputs.resume_from }}-${{ github.run_id }}" in (
        seed_text
    )
    # Package resume is seeded the same way, so packaging never branches on
    # where its inputs came from.
    assert "phase1-converged-${{ inputs.source_run_id }}" in seed_text
    assert "phase1-converged-${{ github.run_id }}" in package_text
    assert "inputs.source_run_id || github.run_id" not in package_text


def test_round_artifact_producers_and_consumers_use_the_same_templates():
    """Cross-check reusable workflow boundaries instead of isolated strings."""

    def artifact_names(path, action):
        steps = [
            step
            for job in _workflow(path)["jobs"].values()
            for step in job.get("steps", [])
        ]
        return {
            step["with"]["name"]
            for step in steps
            if action in step.get("uses", "")
            and isinstance(step.get("with", {}).get("name"), str)
        }

    round_uploads = artifact_names(ROUND_PATH, "upload-artifact")
    round_downloads = artifact_names(ROUND_PATH, "download-artifact")
    main_uploads = artifact_names(WORKFLOW_PATH, "upload-artifact")

    assert {
        "phase1-round${{ inputs.round }}-x86_64-${{ github.run_id }}-${{ inputs.task_key }}",
        "phase1-round${{ inputs.round }}-aarch64-${{ github.run_id }}-${{ inputs.task_key }}",
    }.issubset(round_uploads & round_downloads)
    current_patch = "phase1-patch${{ inputs.round }}-${{ github.run_id }}"
    assert current_patch in round_downloads
    assert (
        "phase1-patch${{ inputs.next_round }}-${{ github.run_id }}"
        in round_uploads
    )

    jobs = _workflow()["jobs"]
    prepare = _job_text(jobs["prepare"])
    replay = _job_text(jobs["replay-aarch64"])
    seed = _job_text(jobs["seed-resume"])
    package = _job_text(jobs["package-candidate"])
    delivery = _job_text(jobs["deliver-fork-pr"])
    assert "phase1-generation-${{ github.run_id }}" in prepare
    assert "phase1-patch1-${{ github.run_id }}" in replay
    assert "phase1-patch${{ inputs.resume_from }}-${{" in seed
    assert "phase1-converged-${{" in package
    assert "phase1-converged-${{ github.run_id }}" in round_uploads
    assert "phase1-candidate-${{" in delivery
    assert "phase1-candidate-${{ github.run_id }}" in main_uploads
    # Terminal evidence is for human diagnosis and must never be promoted.
    assert "phase1-needs-human-" not in package
    assert "phase1-needs-human-" not in delivery


def test_candidate_verify_workflow_does_not_claim_to_check_current_base():
    package = _workflow()["jobs"]["package-candidate"]
    seal = next(
        step
        for step in package["steps"]
        if step.get("name") == "Seal immutable candidate bundle"
    )

    assert "candidate-verify" in seal["run"]
    assert "--current-base-sha" not in seal["run"]
    # It went out with the one-time recovery path it was invented for.
    assert "--current-base-sha" not in WORKFLOW_PATH.read_text()


def test_sealed_candidate_preserves_both_junit_reports():
    seal = next(
        step
        for step in _workflow()["jobs"]["package-candidate"]["steps"]
        if step.get("name") == "Seal immutable candidate bundle"
    )

    assert "native-reports/x86_64.junit.xml" in seal["run"]
    assert "candidate/reports/x86_64.junit.xml" in seal["run"]
    assert "native-reports/aarch64.junit.xml" in seal["run"]
    assert "candidate/reports/aarch64.junit.xml" in seal["run"]


def test_package_keeps_results_json_inside_the_candidate_only():
    steps = {
        step["name"]: step
        for step in _workflow()["jobs"]["package-candidate"]["steps"]
    }

    aggregate = steps["Aggregate dual-architecture result evidence"]["run"]
    final_gate = steps["Enforce final target gates and lint"]["run"]
    assert "--results-output" in aggregate
    assert "${RUNNER_TEMP}/candidate/reports/results.json" in aggregate
    assert "--expected-run-id" not in final_gate


def test_validate_only_jobs_have_no_gitcode_credential_or_write_command():
    jobs = _workflow()["jobs"]

    for name in ("prepare", "seed-resume", "package-candidate"):
        text = _job_text(jobs[name])
        assert "GITCODE_TOKEN" not in text
        assert "fork-deliver" not in text
        assert "issue-contract-test" not in text
    for path in (ROUND_PATH,):
        text = path.read_text()
        assert "GITCODE_TOKEN" not in text
        assert "fork-deliver" not in text
        assert "issue-contract-test" not in text
    for name in PHASE1_ACTIONS:
        text = _action_text(name)
        assert "GITCODE_TOKEN" not in text
        assert "fork-deliver" not in text
        assert "issue-contract-test" not in text
    assert _workflow()["permissions"] == {
        "actions": "read",
        "contents": "read",
    }


def test_only_the_decision_and_replay_stages_receive_a_model_key():
    jobs = _workflow()["jobs"]
    round_workflow = _workflow(ROUND_PATH)
    expected = "${{ secrets.AI_API_KEY || secrets.DEEPSEEK_API_KEY }}"

    for name in ROUNDS:
        key = jobs[name]["secrets"]["DEEPSEEK_API_KEY"]
        assert key == expected
    call = _trigger(round_workflow)["workflow_call"]
    assert call["secrets"]["DEEPSEEK_API_KEY"]["required"] is False
    for name in ARCHITECTURE_JOBS:
        assert "DEEPSEEK_API_KEY" not in _job_text(round_workflow["jobs"][name])
    assert "DEEPSEEK_API_KEY" in _job_text(round_workflow["jobs"]["decide"])
    assert "DEEPSEEK_API_KEY" in _job_text(jobs["prepare"])
    assert "DEEPSEEK_API_KEY" in _job_text(jobs["replay-aarch64"])
    assert "inherit" not in WORKFLOW_PATH.read_text()


def test_fork_pr_reuses_named_artifact_from_exact_validated_run():
    job = _workflow()["jobs"]["deliver-fork-pr"]
    text = _job_text(job)

    assert "inputs.operation == 'fork_pr'" in job["if"]
    assert "inputs.validated_run_id" in text
    assert "phase1-candidate-" in text
    assert "run-id" in text
    assert "fork-deliver" in text
    assert "--delivery-run-id" in text
    assert "github.run_id" in text
    assert "--delivery-run-attempt" in text
    assert "github.run_attempt" in text
    assert "GITCODE_TOKEN" in text
    assert "--token" not in text


def test_fork_pr_falls_back_to_the_resume_candidate_of_the_same_run():
    job = _workflow()["jobs"]["deliver-fork-pr"]
    steps = {step["name"]: step for step in job["steps"]}
    operations = _trigger(_workflow())["workflow_dispatch"][
        "inputs"
    ]["operation"]["options"]

    # One delivery operation covers both candidate shapes.
    assert "fork_pr_resume" not in operations
    assert "fork_pr" in operations
    assert "fork_pr" in steps["Validate validated run ID"]["if"]

    validated = steps["Download validated candidate"]
    resumed = steps["Download resumed candidate"]
    assert validated["with"]["name"] == (
        "phase1-candidate-${{ inputs.validated_run_id }}"
    )
    assert resumed["with"]["name"] == (
        "phase1-resume-candidate-${{ inputs.validated_run_id }}"
    )
    assert "steps.validated_candidate.outcome != 'success'" in resumed["if"]
    for step in (validated, resumed):
        assert "inputs.validated_run_id" in step["with"]["run-id"]

    # Delivering a promotable=false candidate stays an explicit act: without
    # the opt-in, a wrong run ID fails on the validated download instead of
    # falling through and opening a PR from a diagnostic bundle.
    assert validated["continue-on-error"] == (
        "${{ inputs.allow_diagnostic_candidate }}"
    )
    assert "inputs.allow_diagnostic_candidate" in resumed["if"]
    entry_inputs = _trigger(_workflow())["workflow_dispatch"][
        "inputs"
    ]
    assert entry_inputs["allow_diagnostic_candidate"]["default"] is False
    assert entry_inputs["allow_diagnostic_candidate"]["type"] == "boolean"

    provenance = steps["Record delivered candidate provenance"]
    assert "resume-provenance.json" in provenance["run"]
    assert "promotable=false" in provenance["run"]


def test_issue_probe_is_isolated_and_explicit():
    issue_workflow = _workflow(ISSUE_TEST_PATH)
    issue = issue_workflow["jobs"]["issue-contract-test"]
    pipeline_text = WORKFLOW_PATH.read_text()

    # Isolation is now structural: it shares no job with the image pipeline.
    assert set(issue_workflow["jobs"]) == {"issue-contract-test"}
    assert "issue-contract-test" in _job_text(issue)
    assert "--github-run-url" in _job_text(issue)
    assert "github.server_url" in _job_text(issue)
    assert "Meihan-chen/openeuler-docker-images-workflow" not in (
        _job_text(issue)
    )
    assert "GITCODE_TOKEN" in _job_text(issue)
    assert "issue-contract-test" not in pipeline_text
    assert "GITCODE_TOKEN" in _job_text(_workflow()["jobs"]["deliver-fork-pr"])


def test_actions_are_commit_pinned_and_python_install_requires_hashes():
    uses = [
        step["uses"]
        for job in _workflow()["jobs"].values()
        for step in job.get("steps", [])
        if "uses" in step
    ]
    for name in PHASE1_ACTIONS:
        uses.extend(
            step["uses"]
            for step in _action(name)["runs"]["steps"]
            if "uses" in step
        )

    assert uses
    external = [use for use in uses if not use.startswith("./")]
    local = [use for use in uses if use.startswith("./")]
    assert external
    assert all(
        re.fullmatch(r"actions/[^@]+@[0-9a-f]{40}", use) for use in external
    )
    assert local
    assert all(
        (ROOT / use.removeprefix("./") / "action.yml").is_file()
        for use in local
    )

    setup = _action_text("phase1-setup")
    assert "--require-hashes" in setup
    assert ".github/python-phase1.lock.txt" in setup


def test_each_architecture_hands_its_run_builder_back_exactly_once():
    jobs = _workflow()["jobs"]
    workflow_text = WORKFLOW_PATH.read_text()

    # Validation keeps the builder alive for later rounds, so the run is only
    # leak-free if a release job runs even when validation failed.
    for name, architecture, runner_label in (
        ("release-x86-builders", "x86_64", "x64_runner_labels"),
        ("release-arm-builders", "aarch64", "arm64_runner_labels"),
    ):
        job = jobs[name]
        text = _job_text(job)
        assert job["needs"] == list(ROUNDS)
        assert "always()" in job["if"]
        assert "skipped" in job["if"]
        assert runner_label in _squash(job["runs-on"])
        assert "oe-image-" not in _squash(job["runs-on"])
        assert "phase1-native-release" in text
        assert f"--architecture {architecture}" in text
        assert "github.run_id" in text
        assert "GITCODE_TOKEN" not in text

    assert workflow_text.count("phase1-native-release") == 2
    for path in (WORKFLOW_PATH, ROUND_PATH):
        assert "docker buildx rm" not in path.read_text()


def test_test_duplicate_pr_skip_has_an_explicit_production_removal_marker():
    text = WORKFLOW_PATH.read_text()

    assert "TODO(production-duplicate-pr-guard)" in text
    assert "duplicate PR" in text


def test_actionlint_knows_the_confirmed_custom_runner_labels():
    config = yaml.safe_load(ACTIONLINT_CONFIG.read_text())

    assert config["self-hosted-runner"]["labels"] == [
        "oe-image-x86",
        "oe-image-arm64",
        "oe-upgrade-x64",
        "oe-upgrade-arm64",
    ]



def test_jobs_and_run_have_readable_display_names():
    data = _workflow()
    entry = _workflow()

    assert "inputs.operation" in entry["run-name"]
    assert "inputs.app" in entry["run-name"]
    expected = {
        "prepare": "Prepare round 1 candidate",
        "replay-aarch64": "Replay aarch64",
        "seed-resume": "Seed resumed run artifacts",
        "round-1": "Round 1: validate and fix",
        "round-2": "Round 2: validate and fix",
        "round-3": "Round 3: validate and fix",
        "round-4": "Round 4: validate and fix",
        "package-candidate": "Seal and publish final candidate",
        "release-x86-builders": "Clean Environment (x86_64)",
        "release-arm-builders": "Clean Environment (aarch64)",
        "deliver-fork-pr": "Create fork PR from candidate",
        "finalize-trigger-issue": "Finalize trigger Issue",
        "register-upgrade-manifest": "Register app in software manifest",
    }
    assert {
        job_id: job["name"] for job_id, job in data["jobs"].items()
    } == expected
    assert (
        _workflow(ISSUE_TEST_PATH)["jobs"]["issue-contract-test"]["name"]
        == "Test failure Issue lifecycle"
    )




def test_native_jobs_use_exact_self_hosted_labels_and_no_emulation_actions():
    jobs = _workflow()["jobs"]
    round_jobs = _workflow(ROUND_PATH)["jobs"]

    for name in (
        "prepare",
        "release-x86-builders",
    ):
        _assert_architecture_labels(jobs[name], "x64")
    for name in (
        "replay-aarch64",
        "release-arm-builders",
    ):
        _assert_architecture_labels(jobs[name], "arm64")
    for name in (
        "seed-resume",
        "package-candidate",
        "deliver-fork-pr",
        "finalize-trigger-issue",
        "register-upgrade-manifest",
    ):
        _assert_architecture_labels(jobs[name], "neutral")
    assert _workflow(ISSUE_TEST_PATH)["jobs"]["issue-contract-test"][
        "runs-on"
    ] == ["self-hosted", "Linux", "X64", "oe-image-x86"]
    assert _squash(round_jobs["x86_64"]["runs-on"]) == (
        "${{ fromJSON(inputs.x64_runner_labels) }}"
    )
    assert _squash(round_jobs["aarch64"]["runs-on"]) == (
        "${{ fromJSON(inputs.arm64_runner_labels) }}"
    )
    assert _squash(round_jobs["decide"]["runs-on"]) == (
        "${{ fromJSON(inputs.neutral_runner_labels) }}"
    )

    for path in (WORKFLOW_PATH, ROUND_PATH):
        text = path.read_text()
        assert "docker/setup-qemu-action" not in text
        assert "docker/setup-buildx-action" not in text


def test_prepare_uploads_reports_and_diagnostic_patch_after_generation_failure():
    prepare = _workflow()["jobs"]["prepare"]
    steps = {step["name"]: step for step in prepare["steps"]}

    diagnostic_patch = steps["Create failure diagnostic patch"]
    assert "failure()" in diagnostic_patch["if"]
    assert "steps.base.outputs.sha != ''" in diagnostic_patch["if"]
    assert diagnostic_patch["continue-on-error"] is True
    assert diagnostic_patch["uses"] == "./.github/actions/phase1-emit-patch"
    assert diagnostic_patch["with"]["tolerate-missing"] == "true"

    upload = steps["Upload generation artifact"]
    assert "always()" in upload["if"]
    assert "steps.base.outputs.sha != ''" in upload["if"]
    assert upload["with"]["path"] == "${{ runner.temp }}/phase1-prepare/"


def test_hadolint_is_advisory_without_a_project_rule_allowlist():
    package_steps = {
        step["name"]: step
        for step in _workflow()["jobs"]["package-candidate"]["steps"]
    }

    final_gate = package_steps["Enforce final target gates and lint"]
    assert "--ignore" not in final_gate["run"]
    assert "lint_status=0" in final_gate["run"]
    assert "|| lint_status=$?" in final_gate["run"]
    assert "Hadolint advisory exit status" in final_gate["run"]
    assert "candidate/reports/hadolint.txt" in final_gate["run"]
    assert "scripts/harness/gate_diff.py" in final_gate["run"]
    assert "--phase final" in final_gate["run"]
    assert "--ignore DL" not in WORKFLOW_PATH.read_text()


def test_validate_only_lints_inside_generation():
    prepare_steps = {
        step["name"]: step
        for step in _workflow()["jobs"]["prepare"]["steps"]
    }

    generate = prepare_steps["Generate candidate via agent"]
    assert "--hadolint" in generate["run"]
    assert "steps.tools.outputs.hadolint_path" in generate["run"]



def test_a_failed_round_still_publishes_the_evidence_the_decision_needs():
    round_jobs = _workflow(ROUND_PATH)["jobs"]

    for name, architecture in (("x86_64", "x86_64"), ("aarch64", "aarch64")):
        steps = {step.get("name"): step for step in round_jobs[name]["steps"]}
        validate = steps[f"Validate natively ({architecture})"]
        # The decision stage rules on the round, so a failed build must not
        # fail the job before its report is uploaded.
        assert validate["continue-on-error"] is True
        upload = steps[f"Upload round evidence ({architecture})"]
        assert "always()" in upload["if"]
        assert upload["with"]["name"] == (
            "phase1-round${{ inputs.round }}-"
            f"{architecture}"
            + "-${{ github.run_id }}-${{ inputs.task_key }}"
        )
        assert upload["with"]["if-no-files-found"] == "error"


def test_round_replay_turns_only_exhausted_clone_disconnects_into_infra_evidence():
    round_jobs = _workflow(ROUND_PATH)["jobs"]

    for name, architecture in (("x86_64", "x86_64"), ("aarch64", "aarch64")):
        steps = {step.get("name"): step for step in round_jobs[name]["steps"]}
        replay = steps["Replay round candidate"]
        assert replay["id"] == "replay"
        assert replay["with"]["architecture"] == architecture
        assert replay["with"]["evidence-dir"] == (
            "${{ runner.temp }}/phase1-round"
        )

        validate = steps[f"Validate natively ({architecture})"]
        assert "steps.replay.outputs.replayed == 'true'" in validate["if"]

    replay_action = _action("phase1-replay")
    assert replay_action["outputs"]["replayed"]["value"] == (
        "${{ steps.replay.outputs.replayed }}"
    )
    replay_body = replay_action["runs"]["steps"][0]["run"]
    assert "clone_status" in replay_body
    assert 'if [ "${clone_status}" -eq 75 ]' in replay_body
    assert "phase1-infra-evidence" in replay_body
    assert "exit \"${clone_status}\"" in replay_body


def test_summary_markdown_does_not_trigger_single_quote_shellcheck_warning():
    text = WORKFLOW_PATH.read_text()

    assert "printf -- '- Candidate artifact:" not in text
    assert "printf -- '- Promotion input" not in text


def test_shared_stage_steps_live_in_one_composite_action_each():
    workflow_text = WORKFLOW_PATH.read_text()

    for name in PHASE1_ACTIONS:
        assert _action(name)["runs"]["using"] == "composite"

    # Every shared step body exists exactly once, inside its action.
    for fragment in (
        "-m venv",
        "scripts/bootstrap_tools.py",
        "scripts/runner_preflight.py",
        "target-apply-patch",
    ):
        assert fragment not in workflow_text

    setup = _action_text("phase1-setup")
    assert "-m venv" in setup
    assert "scripts/bootstrap_tools.py" in setup
    assert "scripts/runner_preflight.py" in setup
    assert "target-apply-patch" in _action_text("phase1-replay")
    assert "target-create-patch" in _action_text("phase1-emit-patch")


def test_setup_python_is_pinned_to_the_lock_file_abi():
    """锁文件的哈希按 CPython 3.11 生成；托管 Runner 的默认 python3 会随镜像漂移，
    换解释器就会选到另一套平台轮子，--require-hashes 直接失败
    （对应 2026-10-17 monitor_ci_failed_prs 那次 run 的失败）。"""
    setup = _action_text("phase1-setup")

    assert "python-version: '3.11'" in setup
    # 只在 GitHub 托管 Runner 上安装；自托管 Runner 的 python3 本来就是 3.11。
    assert "runner.environment == 'github-hosted'" in setup


def _delegated_setup_step(job):
    steps = job["steps"]
    checkout = next(
        index
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("actions/checkout@")
    )
    # A local action is only resolvable after the repository is checked out,
    # so checkout must stay in the job and precede every local action. Cheap
    # input guards may run first so bad input fails before any provisioning.
    assert all(
        not step.get("uses", "").startswith("./") for step in steps[:checkout]
    )
    setup = steps[checkout + 1]
    assert setup["uses"] == "./.github/actions/phase1-setup"
    return setup



def test_every_native_job_delegates_setup_and_keeps_checkout_in_the_job():
    jobs = _workflow()["jobs"]

    for name, arch, preflight in (
        ("prepare", "x86_64", True),
        (
            "package-candidate",
            "${{ runner.arch == 'ARM64' && 'aarch64' || 'x86_64' }}",
            False,
        ),
    ):
        setup = _delegated_setup_step(jobs[name])
        assert setup["id"] == "tools"
        assert setup["with"]["arch"] == arch
        assert setup["with"].get("preflight", "false") == str(preflight).lower()

    round_jobs = _workflow(ROUND_PATH)["jobs"]
    for name in ARCHITECTURE_JOBS:
        setup = _delegated_setup_step(round_jobs[name])
        assert setup["with"]["preflight"] == "true"
    decide_setup = _delegated_setup_step(round_jobs["decide"])
    assert decide_setup["with"]["arch"] == (
        "${{ runner.arch == 'ARM64' && 'aarch64' || 'x86_64' }}"
    )

    setup = _delegated_setup_step(jobs["deliver-fork-pr"])
    assert "with" not in setup
    issue_setup = _delegated_setup_step(
        _workflow(ISSUE_TEST_PATH)["jobs"]["issue-contract-test"]
    )
    assert "with" not in issue_setup



def test_replay_action_always_pins_the_exact_validated_base_sha():
    replay = _action_text("phase1-replay")

    assert "--expected-sha" in replay
    assert "--branch master" in replay
    # A plain clone would silently drift onto a newer target master.
    assert replay.count("target-clone") == 1

    replays = [
        step
        for path in (WORKFLOW_PATH, ROUND_PATH)
        for job in _workflow(path)["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses") == "./.github/actions/phase1-replay"
    ]
    assert len(replays) == 5
    assert all("input-dir" in step["with"] for step in replays)


def test_emit_patch_action_refuses_a_missing_base_sha_by_default():
    emit = _action(_action_path("phase1-emit-patch").parent.name)
    body = emit["runs"]["steps"][0]["run"]

    assert emit["inputs"]["tolerate-missing"]["default"] == "false"
    assert "exit 2" in body
    assert "exit 0" in body
    assert 'if [ "${TOLERATE_MISSING}" = "true" ]' in body


def test_prepare_replays_dockerfile_in_x86_container_before_uploading():
    steps = _workflow()["jobs"]["prepare"]["steps"]
    names = [step["name"] for step in steps]
    replay = next(
        step for step in steps if step["name"] == "Replay Dockerfile in x86_64 container"
    )
    upload = next(
        step for step in steps if step["name"] == "Upload generation artifact"
    )

    assert names.index("Generate candidate via agent") < names.index(
        "Replay Dockerfile in x86_64 container"
    )
    assert names.index("Replay Dockerfile in x86_64 container") < names.index(
        "Upload generation artifact"
    )
    assert "phase1-replay" in replay["run"]
    assert "--architecture x86_64" in replay["run"]
    assert "--mode generate" in replay["run"]
    assert '--patch-out "${RUNNER_TEMP}/phase1-prepare/changes.patch"' in (
        replay["run"]
    )
    assert "--push" not in replay["run"]
    assert upload["with"]["name"] == "phase1-generation-${{ github.run_id }}"


def test_validate_only_replay_job_never_pushes():
    job = _workflow()["jobs"]["replay-aarch64"]
    steps = {step["name"]: step for step in job["steps"]}
    replay = steps["Replay Dockerfile on aarch64"]

    assert "GITCODE_TOKEN" in replay["env"]
    assert "inputs.operation == 'scenario_one'" in replay["env"]["GITCODE_TOKEN"]
    assert "PUSH_BRANCH" in replay["env"]
    assert "inputs.operation == 'scenario_one'" in replay["env"]["PUSH_BRANCH"]
    assert 'if [ "${PUSH_BRANCH}" = "true" ]' in replay["run"]
    assert "--push" in replay["run"]


def test_arm_replay_produces_patch1_for_non_smoke_operations():
    jobs = _workflow()["jobs"]
    prepare_text = _job_text(jobs["prepare"])
    replay = jobs["replay-aarch64"]
    replay_text = _job_text(replay)
    upload = next(
        step
        for step in replay["steps"]
        if step["name"] == "Upload round 1 candidate"
    )

    assert "phase1-patch1-${{ github.run_id }}" not in prepare_text
    assert upload["with"]["name"] == "phase1-patch1-${{ github.run_id }}"
    assert "phase1-generation-${{ github.run_id }}" in replay_text
    assert "phase1-arm-replay-${{ github.run_id }}" in replay_text


def test_replay_jobs_do_not_build_the_image_natively():
    for name in ("prepare", "replay-aarch64"):
        text = _job_text(_workflow()["jobs"][name])
        assert "phase1-native-validate" not in text
        assert "docker buildx build" not in text


def test_replay_job_uses_the_arm_upgrade_runner_labels():
    job = _workflow()["jobs"]["replay-aarch64"]

    text = _squash(job["runs-on"])
    assert "fromJSON(inputs.arm64_runner_labels" in text
    assert "SCENARIO_ONE_ARM64_RUNNER_LABELS" in text
    assert '"ARM64"' in text
