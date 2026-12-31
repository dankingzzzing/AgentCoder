"""Export one reproducible run, without local settings or neighboring files."""

import io
import json
from zipfile import ZIP_DEFLATED, ZipFile

from .report import review_outputs


def make_bundle(state):
    state.validate()
    public = state.public()
    public.pop("workdir", None)
    views = review_outputs(state)
    files = {**state.artifacts, "report.md": views["report"],
             "state.json": json.dumps(public, ensure_ascii=False, indent=2),
             "evidence.json": json.dumps(views["evidence"], ensure_ascii=False, indent=2),
             "workflow.json": json.dumps(state.graph, ensure_ascii=False, indent=2),
             "README.md": f"# AgentCoder 运行交付\n\n运行 `{state.id}`，状态 `{state.status}`，模式 `{state.mode}`。\n\n"
                          "`report.md` 给出验收结论；`evidence.json` 保存实际快照、差异和测试历史。\n\n"
                          "在 Python 3.10+ 中核对代码与测试后，可执行 `python -m unittest discover -s . -p 'test*.py' -v`。\n"}
    for index, item in enumerate(state.inherited_tests, 1):
        files[f"test_inherited_{index:02d}.py"] = item["source"]
    if state.parent_run_id:
        files['README.md'] += f"\n继承自运行 `{state.parent_run_id}`；所有 `test_inherited_*.py` 均保留上一轮回归测试原文。\n"
    if state.test_module != 'solution' and 'solution.py' in state.artifacts:
        files[state.test_module+'.py'] = state.artifacts['solution.py']
        files['README.md'] += f"\n`{state.test_module}.py` 与 `solution.py` 是同一实现，供原始回归测试按原模块名导入。\n"
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode("utf-8"))
    return buffer.getvalue()
