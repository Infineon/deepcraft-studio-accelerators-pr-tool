"""Where each commit chunk is pushed, so an open pull request changes only once.

The accelerators PR build starts on every push to the branch of an open pull
request. A large submission is pushed in several chunks, and each chunk would
start its own build on a project that is not finished yet.

When a pull request is already open and there is more than one chunk, the
chunks go to a side branch instead. The pull request branch is pushed once,
after the last chunk, so the build runs on the finished submission.

Each run has its own side branch, named after the project, the account, and the
time (``pr-tool-chunks/<branch>/<account>-<UTC time>``), so two runs never share
one. A run that is interrupted can leave its side branch behind. A later run of
the same project removes those once they are a day old. A younger side branch may
belong to a run that is still going, so the user is asked before it is deleted.
The one exception is a retry inside the same run: it removes the side branches its
own earlier attempts made, without asking.

The functions that take ``git`` expect the tool's ``Cli.git``; everything else
only builds arguments or reads text.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from subprocess import DEVNULL, PIPE
from typing import NamedTuple

OPEN_PR_STATE = 'OPEN'
# Project branches are named after folders, so they never contain a slash. A side
# branch under this prefix cannot be the branch of another project.
STAGING_PREFIX = 'pr-tool-chunks/'
STAGING_TIME_FORMAT = '%Y%m%dT%H%M%SZ'
# A side branch older than this belongs to a run that is no longer alive.
STAGING_MAX_AGE = timedelta(hours=24)

_STAGING_LEAF = re.compile(r'^(?P<actor>[A-Za-z0-9-]+)-(?P<stamp>\d{8}T\d{6}Z)$')
_UNSAFE_ACTOR_CHARS = re.compile(r'[^A-Za-z0-9-]')

GitRunner = Callable[..., object]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def direct_push_args(*, force_with_lease: bool = False) -> list[str]:
    """Arguments that push the current commit to the branch of the same name."""
    args = ['push', '-u', 'origin', 'HEAD']
    if force_with_lease:
        args.insert(1, '--force-with-lease')
    return args


def delete_branch_args(branch: str) -> list[str]:
    """Arguments that delete a branch on the fork."""
    return ['push', 'origin', '--delete', branch]


def _branch_prefix(branch_name: str) -> str:
    return f'{STAGING_PREFIX}{branch_name}'


def staging_branch_name(
    branch_name: str, actor: str, now: datetime | None = None,
) -> str:
    """Side branch for one run: ``pr-tool-chunks/<branch>/<account>-<UTC time>``."""
    account = _UNSAFE_ACTOR_CHARS.sub('-', actor).strip('-') or 'user'
    stamp = (now or utc_now()).astimezone(timezone.utc).strftime(STAGING_TIME_FORMAT)
    return f'{_branch_prefix(branch_name)}/{account}-{stamp}'


def staging_timestamp(branch: str) -> datetime | None:
    """When a side branch was made, read from its name, or ``None`` if it has no time."""
    match = _STAGING_LEAF.match(branch.rsplit('/', 1)[-1])
    if match is None:
        return None
    try:
        made = datetime.strptime(match.group('stamp'), STAGING_TIME_FORMAT)
    except ValueError:
        return None
    return made.replace(tzinfo=timezone.utc)


def sort_leftover_staging_branches(
    refs: Iterable[str],
    branch_name: str,
    *,
    now: datetime,
    max_age: timedelta = STAGING_MAX_AGE,
    own: Collection[str] = (),
) -> tuple[list[str], list[str]]:
    """Split the side branches of ``branch_name`` into ``(stale, recent)``.

    ``stale`` are the ones no live run can still be using: older than ``max_age``,
    or named in ``own``. ``own`` holds the side branches made by earlier attempts
    of the run that is asking, which are dead whatever their age. ``recent`` are
    the rest, which the user is asked about before deletion. The bare
    ``pr-tool-chunks/<branch>`` of an earlier naming scheme is always stale,
    because it would block every new side branch under it. Only this project's
    prefix is matched, so another project's side branches are never included.
    """
    prefix = _branch_prefix(branch_name)
    stale: list[str] = []
    recent: list[str] = []
    for ref in refs:
        name = ref.removeprefix('refs/heads/')
        if name == prefix:
            stale.append(name)
        elif name.startswith(f'{prefix}/'):
            made = staging_timestamp(name)
            if name in own or (made is not None and now - made > max_age):
                stale.append(name)
            else:
                recent.append(name)
    return stale, recent


def list_staging_args(branch_name: str) -> list[str]:
    """Arguments that list the side branches of one project on the fork."""
    prefix = _branch_prefix(branch_name)
    return ['ls-remote', '--heads', 'origin', f'refs/heads/{prefix}', f'refs/heads/{prefix}/*']


def parse_ls_remote_refs(output: str) -> list[str]:
    """Branch refs (``refs/heads/...``) from ``git ls-remote`` output."""
    refs = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].startswith('refs/heads/'):
            refs.append(parts[1])
    return refs


def _branch_is_gone(git: GitRunner, branch: str) -> bool:
    """True when the fork confirms the branch does not exist (``ls-remote`` exits 2)."""
    code = git(
        ['ls-remote', '--exit-code', '--heads', 'origin', f'refs/heads/{branch}'],
        check=False, quiet_stderr=True, stdout=DEVNULL,
    )
    return code == 2


def delete_staging_branch(
    git: GitRunner,
    branch: str,
    *,
    attempts: int = 3,
    delay_s: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Delete a side branch from the fork, retrying a failed attempt.

    Returns ``False`` only when the branch is still there after every attempt.
    A branch that is already gone counts as deleted.
    """
    for attempt in range(1, attempts + 1):
        if git(delete_branch_args(branch), check=False, quiet_stderr=True) == 0:
            return True
        if _branch_is_gone(git, branch):
            return True
        if attempt < attempts:
            sleep(delay_s * attempt)
    return False


def abandon_staging_branches(git: GitRunner, branches: list[str]) -> list[str]:
    """Delete side branches of a run that was interrupted, one attempt each; return the ones left.

    Used on Ctrl+C, so it does not wait between attempts. A delete that is itself
    interrupted stops the loop, and every branch not yet tried is returned as left.
    """
    left: list[str] = []
    for position, name in enumerate(branches):
        try:
            if not delete_staging_branch(git, name, attempts=1):
                left.append(name)
        except KeyboardInterrupt:
            left.extend(branches[position:])
            break
    return left


class LeftoverCleanup(NamedTuple):
    """What ``remove_leftover_staging_branches`` did with the branches it chose to delete."""

    removed: list[str]
    # Chosen for deletion, but still on the fork after the attempt.
    failed: list[str]


def remove_leftover_staging_branches(
    git: GitRunner,
    branch_name: str,
    *,
    confirm_recent: Callable[[list[str]], bool],
    own: Collection[str] = (),
    now: datetime | None = None,
    max_age: timedelta = STAGING_MAX_AGE,
) -> LeftoverCleanup:
    """Delete the side branches of this project left by earlier runs.

    Stale branches are deleted, and so are the ones named in ``own``: side branches
    that earlier attempts of this same run made and abandoned, such as before a
    network retry. If there are recent ones, ``confirm_recent`` is called with
    their names, and they are deleted only when it returns True.
    Best effort: a branch that cannot be listed is skipped, and one that cannot be
    deleted is reported in ``failed``. The run goes on either way, because a
    leftover branch does no harm.
    """
    output = git(list_staging_args(branch_name), stdout=PIPE, check=False, quiet_stderr=True)
    refs = parse_ls_remote_refs(output if isinstance(output, str) else '')
    stale, recent = sort_leftover_staging_branches(
        refs, branch_name, now=now or utc_now(), max_age=max_age, own=own,
    )
    to_delete = list(stale)
    if recent and confirm_recent(recent):
        to_delete.extend(recent)
    removed: list[str] = []
    failed: list[str] = []
    for name in to_delete:
        if delete_staging_branch(git, name, attempts=1):
            removed.append(name)
        else:
            failed.append(name)
    return LeftoverCleanup(removed, failed)


def should_stage_chunks(pr_state: str | None, push_count: int) -> bool:
    """True when chunks must stay off the branch of an open pull request.

    One push is already a single update. A branch without an open pull request
    starts no build, so its chunks can go straight to the branch.
    """
    return pr_state == OPEN_PR_STATE and push_count > 1


@dataclass(frozen=True)
class ChunkPushPlan:
    """How the chunks of one submission are pushed."""

    branch_name: str
    # ``None`` pushes every chunk straight to ``branch_name``.
    staging_branch: str | None = None
    # Set after the fork branch was reset, so the push replaces the old history.
    force_with_lease: bool = False

    @classmethod
    def create(
        cls,
        branch_name: str,
        pr_state: str | None,
        push_count: int,
        *,
        actor: str,
        branch_was_reset: bool = False,
        now: datetime | None = None,
    ) -> 'ChunkPushPlan':
        """Plan the pushes. ``actor`` is the GitHub account that runs the tool."""
        if should_stage_chunks(pr_state, push_count):
            return cls(
                branch_name,
                staging_branch=staging_branch_name(branch_name, actor, now),
            )
        return cls(branch_name, force_with_lease=branch_was_reset)

    @property
    def staged(self) -> bool:
        return self.staging_branch is not None

    @property
    def chunk_push_args(self) -> list[str]:
        """Push for each chunk: the side branch when staged, else the branch itself."""
        if self.staging_branch is not None:
            return ['push', 'origin', f'HEAD:refs/heads/{self.staging_branch}']
        return direct_push_args(force_with_lease=self.force_with_lease)

    @property
    def final_push_args(self) -> list[str] | None:
        """The one push that updates the pull request branch, or ``None`` if not staged.

        Every object is already on the fork from the side branch, so this push
        sends no file data.
        """
        return direct_push_args() if self.staged else None

    @property
    def delete_staging_args(self) -> list[str] | None:
        """Push that removes the side branch, or ``None`` if not staged."""
        if self.staging_branch is None:
            return None
        return delete_branch_args(self.staging_branch)
