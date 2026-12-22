from __future__ import annotations

from app.core.exceptions import AuthFailed
from app.core.security import verify_password
from app.db.session import session_scope
from app.models.org import User
from app.repositories import user_repo


def _to_out(user: User) -> dict:
    return {
        "id": user.id,
        "emp_no": user.emp_no,
        "name": user.name,
        "dept": user.dept.name,
        "role": user.role,
        "clearance": user.clearance,
    }


def authenticate(emp_no: str, password: str) -> dict:
    with session_scope() as s:
        user = user_repo.get_by_emp_no(s, emp_no)
        if user is None or not verify_password(password, user.password_hash):
            raise AuthFailed()
        return _to_out(user)


def get_me(emp_no: str) -> dict:
    with session_scope() as s:
        user = user_repo.get_by_emp_no(s, emp_no)
        if user is None:
            raise AuthFailed()
        return _to_out(user)
