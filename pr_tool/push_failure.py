"""How a failed submission is explained to the user.

``is_rejected_update`` recognises the push GitHub refuses when the branch moved
after this run cloned it. ``print_pull_request_failure`` says what was changed
and whether running the tool again is safe.
"""

from subprocess import CalledProcessError

from cli import called_process_error_text, print_header
from constants import ICON_ERROR, ICON_INFO, ICON_WARNING

REJECTED_UPDATE_MARKERS = ('non-fast-forward', '(fetch first)', '(stale info)')


def is_rejected_update(exc: BaseException) -> bool:
    """True when GitHub refused a push because the branch moved after this run cloned it."""
    if not isinstance(exc, CalledProcessError):
        return False
    text = called_process_error_text(exc)
    return any(marker in text for marker in REJECTED_UPDATE_MARKERS)


def print_pull_request_failure(exc: BaseException, pr_branch_updated: bool) -> None:
    """Explain a failed submission and whether running the tool again is safe."""
    print_header('Pull Request Failed', icon=ICON_ERROR)
    print(f'  {ICON_ERROR} Something went wrong while creating/updating the PR.')
    print(f'  {ICON_ERROR} Error: {exc}')
    print()
    if is_rejected_update(exc):
        print(f'  {ICON_WARNING} GitHub refused the update because the branch on your fork')
        print('  changed after this run started, for example from another run of the tool.')
        print('  Nothing was overwritten.')
    if pr_branch_updated:
        print(f'  {ICON_INFO} Your pull request was updated before this failure.')
    else:
        print(f'  {ICON_INFO} Your pull request was not changed.')
    print(f'  {ICON_INFO} Running the tool again on the same project is safe: it starts from')
    print('  the branch as it is now and pushes only what is still missing.')
    print(f'  {ICON_INFO} Check your fork on GitHub if you want to confirm what is there.')
    print()
