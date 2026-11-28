"""Ví dụ một phase. Sao file này thành 10_<tên phase>.py rồi sửa; xoá file ví dụ khi đã có task thật.

Mỗi file dữ liệu định nghĩa PHASE (dict) và TASKS (list), có thể thêm IDEAS (ý tưởng mà task phủ).
Quy tắc dữ liệu (run.ps1 validate kiểm): mã task dạng T-<PHASE>-NN, phụ thuộc phải ở nhóm trước, hai task cùng nhóm
không chung file, file "owns" phải có sẵn hoặc do task trước tạo, mỗi phase đúng một cổng ở nhóm cuối.
"""
from dsl import T, C, cmd, doc, manual, gate_task

PHASE = {
    "key": "EX",              # mã phase, chữ in hoa và số
    "order": 1,               # thứ tự chạy giữa các phase
    "name": "Ví dụ",
    "goal": "Thêm một module tính tổng và tài liệu của nó",
    "gate": "Module chạy đúng, tài liệu đủ, người duyệt đồng ý",
    "armed": True,            # False: phase mới phác, chưa được start task
}

IDEAS = {
    "I-SUM": {"name": "Hàm cộng có test", "group": "core"},
}

TASKS = [
    T("T-EX-01", "Hàm cộng", "EX", 1, "S",
      new=["src/calc.py", "tests/test_calc.py"],
      ideas=["I-SUM"],
      work="Viết src/calc.py có hàm add(a, b) và tests/test_calc.py kiểm add(2, 3) == 5.",
      avoid="Không thêm thư viện ngoài.",
      criteria=[
          C("Test của hàm cộng đạt",
            cmd(["python", "-m", "pytest", "-q", "tests/test_calc.py"], name="test_calc", expect="passed")),
      ]),

    T("T-EX-02", "Tài liệu module", "EX", 2, "S", deps=["T-EX-01"],
      new=["docs/calc.md"],
      work="Viết docs/calc.md có mục Cách dùng và Giới hạn.",
      criteria=[
          C("Tài liệu có đủ mục", doc("docs/calc.md", "Cách dùng", "Giới hạn")),
          C("Người duyệt đọc thấy dễ hiểu", manual("doc-read", "Mở docs/calc.md, đọc thử, thấy dễ hiểu thì duyệt")),
      ]),

    gate_task("EX", 3, "Phase ví dụ chạy đúng và dùng được"),
]
