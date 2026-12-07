import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from concierge.requests import Comment
from pipeline.forge import RunState, run_command
from pipeline.run_dir import run_path

READY = "factory:ready"
RUNNING = "factory:running"


@dataclass(frozen=True)
class ReadyIssue:
    number: int
    title: str


class GitHubLabels:
    """One repo's factory labels, through `gh`, under the user's own login."""

    def __init__(self, repo: Path, run: Callable[..., str] = run_command) -> None:
        self.repo = repo
        self.run = run

    def ready(self) -> list[ReadyIssue]:
        output = self.run(("gh", "issue", "list", "--label", READY, "--state", "open", "--json", "number,title"), self.repo, retry=True)
        return sorted((ReadyIssue(issue["number"], issue["title"]) for issue in json.loads(output)), key=lambda issue: issue.number)

    def relabel(self, number: int, old: str, new: str) -> None:
        self.run(("gh", "issue", "edit", str(number), "--remove-label", old, "--add-label", new), self.repo)


class GitHubIssue:
    """One run's issue, through `gh`, under the user's own login."""

    def __init__(self, repo: Path, slug: str, run: Callable[..., str] = run_command) -> None:
        self.repo = repo
        self.slug = slug
        self.run = run

    def comments(self) -> list[Comment]:
        if not (url := self._state().issue_url):
            return []
        output = self.run(("gh", "issue", "view", url, "--json", "comments"), self.repo, retry=True)
        return [Comment(int(c["url"].rsplit("-", 1)[1]), c["url"], c["body"], c["authorAssociation"]) for c in json.loads(output)["comments"]]

    def post(self, body: str) -> int:
        return int(self.run(("gh", "api", "-X", "POST", f"{self._issue_endpoint()}/comments", "-f", f"body={body}", "--jq", ".id"), self.repo))

    def delete(self, comment_id: int) -> None:
        owner_repo = "/".join(self._state().issue_url.split("/")[3:5])
        self.run(("gh", "api", "-X", "DELETE", f"repos/{owner_repo}/issues/comments/{comment_id}"), self.repo)

    def head(self) -> str:
        state = self._state()
        return self.run(("git", "rev-parse", "HEAD"), Path(state.worktree) if state.worktree else self.repo)

    def _state(self) -> RunState:
        return RunState.load(run_path(self.repo, self.slug) / "state.json")

    def _issue_endpoint(self) -> str:
        *_, owner, repo, _, number = self._state().issue_url.split("/")
        return f"repos/{owner}/{repo}/issues/{number}"
