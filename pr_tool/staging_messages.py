"""What the tool prints and asks about side branches on the fork.

The side branch logic itself is in ``chunk_push``. These functions only show
the user what happened and, for the recent-branch question, read the answer.
"""

from constants import ICON_INFO, ICON_WARNING
from metadata.prompts import confirm


def _print_staging_delete_commands(
    user: str, target_repo, staging_branches: list[str], gh_executable: str,
) -> None:
    """Print the ``gh`` command that deletes each side branch from the fork."""
    print('  To delete it now, run:' if len(staging_branches) == 1 else '  To delete them now, run:')
    for staging_branch in staging_branches:
        print(
            f'      gh api -X DELETE repos/{user}/{target_repo.repo_name}'
            f'/git/refs/heads/{staging_branch}',
        )
    print(f'  {ICON_INFO} If gh is not on your PATH, use {gh_executable} instead of gh.')


def _print_later_run_note(count: int) -> None:
    """Say what a later run does with side branches that are still on the fork."""
    if count == 1:
        print(f'  {ICON_INFO} A later run of the tool removes it. It asks first if the branch is')
        print('  less than 24 hours old, since another run may still be using it.')
    else:
        print(f'  {ICON_INFO} A later run of the tool removes them. It asks first about the')
        print('  branches less than 24 hours old, since another run may still be using them.')


def print_staging_branch_left(user: str, target_repo, staging_branch: str, gh_executable: str) -> None:
    """Say that the pull request is updated but its temporary branch is still on the fork."""
    print()
    print('=' * 60)
    print(f'  {ICON_WARNING} The pull request was updated, but the temporary branch')
    print(f'  "{staging_branch}" could not be deleted from your fork.')
    print('=' * 60)
    print(f'  {ICON_INFO} It does not start a build or change the pull request.')
    _print_later_run_note(1)
    _print_staging_delete_commands(user, target_repo, [staging_branch], gh_executable)
    print('=' * 60)
    print()


def print_leftover_branches_kept(
    user: str, target_repo, staging_branches: list[str], gh_executable: str,
) -> None:
    """Say that side branches from earlier runs could not be deleted before this run."""
    count = len(staging_branches)
    print()
    print('=' * 60)
    print(
        f'  {ICON_WARNING} Could not delete {count} side branch{"es" if count != 1 else ""}'
        ' left by earlier runs:',
    )
    for staging_branch in staging_branches:
        print(f'      {staging_branch}')
    print('=' * 60)
    print(f'  {ICON_INFO} They do not start a build or change your pull request, so this run')
    print('  goes on, and a later run tries again. If a push fails with a name conflict,')
    print('  delete them with the commands below.')
    _print_staging_delete_commands(user, target_repo, staging_branches, gh_executable)
    print('=' * 60)
    print()


def ask_about_recent_staging_branches(names: list[str]) -> bool:
    """Ask before deleting side branches younger than a day; True means delete them."""
    print()
    print('=' * 60)
    print(f'  {ICON_WARNING} These side branches are less than 24 hours old:')
    for name in names:
        print(f'      {name}')
    print(f'  {ICON_INFO} They may be left by an earlier run, or belong to a run still going.')
    print('=' * 60)
    question = (
        'Do you want to delete those or not? '
        'Be aware that you might delete branches involved in ongoing processes.'
    )
    if confirm(question):
        return True
    print(f'  {ICON_INFO} Left in place.')
    return False


def print_abandoned_branches(
    user: str, target_repo, staging_branches: list[str], left: list[str], gh_executable: str,
) -> None:
    """Report this run's side branches after it stops: removed, or listed with their commands.

    ``left`` is the part of ``staging_branches`` that is still on the fork.
    """
    if not staging_branches:
        return
    if not left:
        plural = 'es' if len(staging_branches) != 1 else ''
        print(f'  {ICON_INFO} Removed the temporary branch{plural} from your fork.')
        return
    plural = 'es' if len(left) != 1 else ''
    print(f'  {ICON_WARNING} Could not remove the temporary branch{plural} from your fork:')
    for name in left:
        print(f'      {name}')
    _print_later_run_note(len(left))
    _print_staging_delete_commands(user, target_repo, left, gh_executable)
