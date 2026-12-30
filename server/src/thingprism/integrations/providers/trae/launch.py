"""Starting TRAE via CLI or desktop."""

from ..base import LaunchPlan, LaunchRequest, OpenMode
from ..common.electron import electron_args


class TraeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        return LaunchPlan(args=tuple(request.args))
