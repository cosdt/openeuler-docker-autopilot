"""CAS-backed claim state store on a dedicated Git state branch."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Mapping

from scripts.lib.intake.models import ClaimRecord, IntakeContractError


class ClaimStoreError(IntakeContractError):
    """Base error for claim state storage."""


class ClaimAlreadyExistsError(ClaimStoreError):
    """Raised when a create races with an existing claim file."""


class ClaimConflictError(ClaimStoreError):
    """Raised when optimistic concurrency loses a race."""


class ClaimNotFoundError(ClaimStoreError):
    """Raised when a claim file does not exist."""


@dataclass(frozen=True)
class StoredClaim:
    record: ClaimRecord
    sha: str
    path: str = ""


class ClaimStore(ABC):
    """Storage contract used by the claim policy and dispatcher."""

    @abstractmethod
    def ensure_ready(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def get(self, claim_id: str) -> StoredClaim | None:
        raise NotImplementedError

    @abstractmethod
    def create(self, record: ClaimRecord) -> StoredClaim:
        raise NotImplementedError

    @abstractmethod
    def update(self, record: ClaimRecord, expected_sha: str) -> StoredClaim:
        raise NotImplementedError

    @abstractmethod
    def list_all(self) -> list[StoredClaim]:
        raise NotImplementedError


class InMemoryClaimStore(ClaimStore):
    """Small deterministic store for unit tests and local dry runs."""

    def __init__(self) -> None:
        self._items: dict[str, StoredClaim] = {}
        self._version = 0

    def ensure_ready(self) -> None:
        return None

    def _next_sha(self) -> str:
        self._version += 1
        return hashlib.sha1(f"mem-{self._version}".encode()).hexdigest()

    def get(self, claim_id: str) -> StoredClaim | None:
        return self._items.get(claim_id)

    def create(self, record: ClaimRecord) -> StoredClaim:
        if record.claim_id in self._items:
            raise ClaimAlreadyExistsError(record.claim_id)
        stored = StoredClaim(
            record=record,
            sha=self._next_sha(),
            path=f"claims/{record.claim_id}.json",
        )
        self._items[record.claim_id] = stored
        return stored

    def update(self, record: ClaimRecord, expected_sha: str) -> StoredClaim:
        existing = self._items.get(record.claim_id)
        if existing is None:
            raise ClaimNotFoundError(record.claim_id)
        if existing.sha != expected_sha:
            raise ClaimConflictError(record.claim_id)
        stored = StoredClaim(
            record=record,
            sha=self._next_sha(),
            path=existing.path,
        )
        self._items[record.claim_id] = stored
        return stored

    def list_all(self) -> list[StoredClaim]:
        return sorted(self._items.values(), key=lambda item: item.record.claim_id)


@dataclass(frozen=True)
class GitHubRequest:
    method: str
    path: str
    params: Mapping[str, object] = field(default_factory=dict)
    json_body: object | None = None


@dataclass(frozen=True)
class GitHubResponse:
    status: int
    payload: object


GitHubTransport = Callable[[GitHubRequest], GitHubResponse]


class _UrllibGitHubTransport:
    def __init__(self, api_base: str, token: str, timeout: float):
        self.api_base = api_base.rstrip("/")
        self._token = token
        self.timeout = timeout

    def __call__(self, request: GitHubRequest) -> GitHubResponse:
        query = urllib.parse.urlencode(request.params)
        url = f"{self.api_base}{request.path}"
        if query:
            url = f"{url}?{query}"
        data = None
        if request.json_body is not None:
            data = json.dumps(request.json_body, ensure_ascii=False).encode("utf-8")
        http_request = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "openeuler-autopilot-intake/1.0",
            },
            method=request.method,
        )
        try:
            with urllib.request.urlopen(
                http_request, timeout=self.timeout
            ) as response:
                raw = response.read()
                payload: object = {}
                if raw:
                    try:
                        payload = json.loads(raw)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        payload = raw.decode("utf-8", errors="replace")
                return GitHubResponse(status=int(response.status), payload=payload)
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                payload = json.loads(raw) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = raw.decode("utf-8", errors="replace")
            return GitHubResponse(status=int(error.code), payload=payload)
        except urllib.error.URLError as error:
            return GitHubResponse(status=0, payload={"message": str(error.reason)})


class GitHubContentsClaimStore(ClaimStore):
    """Per-claim JSON files in a dedicated orphan branch with `sha` CAS."""

    def __init__(
        self,
        *,
        token: str,
        repository: str,
        branch: str = "autopilot-state",
        transport: GitHubTransport | None = None,
        api_base: str = "https://api.github.com",
        timeout: float = 30,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not token:
            raise ClaimStoreError("GitHub token is required for ClaimStore")
        owner, separator, repo = repository.partition("/")
        if not separator or not owner or not repo or "/" in repo:
            raise ClaimStoreError("repository must be owner/repo")
        if not branch or branch.startswith("refs/"):
            raise ClaimStoreError("state branch name is invalid")
        self._owner = owner
        self._repo = repo
        self.repository = repository
        self.branch = branch
        self._token = token
        self._transport = transport or _UrllibGitHubTransport(
            api_base, token, timeout
        )
        self._sleep = sleep
        self._ready = False

    def _path(self, suffix: str) -> str:
        return f"/repos/{self._owner}/{self._repo}{suffix}"

    def _request(
        self,
        method: str,
        suffix: str,
        *,
        params: Mapping[str, object] | None = None,
        json_body: object | None = None,
    ) -> GitHubResponse:
        request = GitHubRequest(
            method=method,
            path=self._path(suffix),
            params=dict(params or {}),
            json_body=json_body,
        )
        attempts = 0
        while True:
            attempts += 1
            response = self._transport(request)
            transient_read = method == "GET" and (
                response.status == 0
                or response.status == 429
                or response.status >= 500
            )
            if not transient_read or attempts >= 3:
                break
            self._sleep(2 ** (attempts - 1))
        return response

    @staticmethod
    def _redact(payload: object, token: str) -> str:
        detail = json.dumps(payload, ensure_ascii=False, default=str)
        detail = detail.replace(token, "REDACTED")
        return detail[:1000]

    def _raise_for_status(
        self, method: str, suffix: str, response: GitHubResponse
    ) -> object:
        if 200 <= response.status < 300:
            return response.payload
        raise ClaimStoreError(
            f"GitHub API {method} {suffix} failed with status "
            f"{response.status}: {self._redact(response.payload, self._token)}"
        )

    def ensure_ready(self) -> None:
        if self._ready:
            return
        branch_response = self._request(
            "GET", f"/branches/{self.branch}"
        )
        if branch_response.status == 200:
            self._ready = True
            return
        if branch_response.status != 404:
            self._raise_for_status(
                "GET", f"/branches/{self.branch}", branch_response
            )
        # Create an orphan branch with one initial file using Git Data API.
        tree_response = self._request(
            "POST",
            "/git/trees",
            json_body={
                "tree": [
                    {
                        "path": "README.md",
                        "mode": "100644",
                        "type": "blob",
                        "content": (
                            "Autopilot claim state branch. "
                            "Managed by scripts/lib/intake/claim_store.py.\n"
                        ),
                    }
                ]
            },
        )
        tree_payload = self._raise_for_status(
            "POST", "/git/trees", tree_response
        )
        tree_sha = (
            tree_payload.get("sha")
            if isinstance(tree_payload, Mapping)
            else ""
        )
        if not tree_sha:
            raise ClaimStoreError("GitHub tree response has no sha")
        commit_response = self._request(
            "POST",
            "/git/commits",
            json_body={
                "message": "chore: initialize autopilot state branch",
                "tree": tree_sha,
                "parents": [],
            },
        )
        commit_payload = self._raise_for_status(
            "POST", "/git/commits", commit_response
        )
        commit_sha = (
            commit_payload.get("sha")
            if isinstance(commit_payload, Mapping)
            else ""
        )
        if not commit_sha:
            raise ClaimStoreError("GitHub commit response has no sha")
        ref_response = self._request(
            "POST",
            "/git/refs",
            json_body={
                "ref": f"refs/heads/{self.branch}",
                "sha": commit_sha,
            },
        )
        if ref_response.status not in {200, 201}:
            # Another runner may have initialized the branch concurrently.
            recheck = self._request("GET", f"/branches/{self.branch}")
            if recheck.status != 200:
                self._raise_for_status(
                    "POST", "/git/refs", ref_response
                )
        self._ready = True

    def _claim_path(self, claim_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", claim_id):
            raise ClaimStoreError("claim_id contains unsafe characters")
        return f"claims/{claim_id}.json"

    def _parse_item(self, item: Mapping[str, object]) -> StoredClaim:
        content_raw = item.get("content")
        if not isinstance(content_raw, str):
            raise ClaimStoreError("claim file has no content")
        try:
            decoded = base64.b64decode(content_raw).decode("utf-8")
            payload = json.loads(decoded)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ClaimStoreError("claim file is not valid JSON") from error
        if not isinstance(payload, Mapping):
            raise ClaimStoreError("claim file must contain an object")
        record = ClaimRecord.from_mapping(payload)
        sha = str(item.get("sha") or "")
        path = str(item.get("path") or "")
        if not sha:
            raise ClaimStoreError("claim file has no sha")
        return StoredClaim(record=record, sha=sha, path=path)

    def get(self, claim_id: str) -> StoredClaim | None:
        suffix = f"/contents/{self._claim_path(claim_id)}"
        response = self._request(
            "GET", suffix, params={"ref": self.branch}
        )
        if response.status == 404:
            return None
        payload = self._raise_for_status("GET", suffix, response)
        if not isinstance(payload, Mapping):
            raise ClaimStoreError("GitHub contents response must be an object")
        return self._parse_item(payload)

    def _write(
        self,
        record: ClaimRecord,
        *,
        message: str,
        sha: str = "",
    ) -> StoredClaim:
        path = self._claim_path(record.claim_id)
        encoded = base64.b64encode(
            json.dumps(
                record.to_dict(),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
        ).decode("ascii")
        body: dict[str, object] = {
            "message": message,
            "content": encoded,
            "branch": self.branch,
        }
        if sha:
            body["sha"] = sha
        suffix = f"/contents/{path}"
        response = self._request("PUT", suffix, json_body=body)
        if response.status in {200, 201}:
            payload = response.payload
            content_info = (
                payload.get("content")
                if isinstance(payload, Mapping)
                else None
            )
            new_sha = (
                str(content_info.get("sha") or "")
                if isinstance(content_info, Mapping)
                else ""
            )
            if not new_sha:
                existing = self.get(record.claim_id)
                if existing is None:
                    raise ClaimStoreError("updated claim file is not readable")
                return existing
            return StoredClaim(
                record=record,
                sha=new_sha,
                path=path,
            )
        if response.status in {409, 422}:
            if sha:
                raise ClaimConflictError(record.claim_id) from None
            raise ClaimAlreadyExistsError(record.claim_id) from None
        self._raise_for_status("PUT", suffix, response)
        raise AssertionError("unreachable")

    def create(self, record: ClaimRecord) -> StoredClaim:
        self.ensure_ready()
        return self._write(
            record,
            message=f"claim({record.issue_number}): {record.state}",
        )

    def update(self, record: ClaimRecord, expected_sha: str) -> StoredClaim:
        if not expected_sha:
            raise ClaimStoreError("expected_sha is required for update")
        self.ensure_ready()
        return self._write(
            record,
            message=f"claim({record.issue_number}): {record.state}",
            sha=expected_sha,
        )

    def list_all(self) -> list[StoredClaim]:
        suffix = "/contents/claims"
        response = self._request(
            "GET", suffix, params={"ref": self.branch}
        )
        if response.status == 404:
            return []
        payload = self._raise_for_status("GET", suffix, response)
        if not isinstance(payload, list):
            raise ClaimStoreError("GitHub claims directory must be an array")
        claims: list[StoredClaim] = []
        for item in payload:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name") or "")
            if not name.endswith(".json"):
                continue
            claim_id = name[: -len(".json")]
            stored = self.get(claim_id)
            if stored is not None:
                claims.append(stored)
        return sorted(claims, key=lambda item: item.record.claim_id)
