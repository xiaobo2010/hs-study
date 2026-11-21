from app.schemas.common import APIModel


class UserOut(APIModel):
    id: int
    authentik_uid: str
    username: str | None = None
    email: str | None = None
    name: str | None = None
    role: str


class SessionOut(APIModel):
    user: UserOut
    role: str
    groups: list[str]
