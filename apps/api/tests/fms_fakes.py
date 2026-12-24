"""Shared by the FMS tests: the tops of tabs, taken from whatever READER the test put in."""
from app import departments as dp


async def heads(system, tabs, raw=False):
    return {t: [["" if v is None else str(v) for v in r] for r in (await dp.READER({**system, "tab": t}))[:dp.HEAD_ROWS]]
            for t in tabs}
