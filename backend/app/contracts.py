from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

Role = Literal["OWNER", "MANAGER", "CASHIER"]
Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9_-]{2,48}$"
    ),
]
Password = Annotated[SecretStr, Field(min_length=10, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    shop_code: Identifier
    username: Identifier
    password: Password


class Register(Login):
    shop_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class Hire(Input):
    username: Identifier
    password: Password
    role: Role
    confirm: Literal[True]


class Change(Input):
    role: Role | None = None
    active: bool | None = None
    confirm: Literal[True]

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if self.role is None and self.active is None:
            raise ValueError("Missing change")
        return self


class StepUp(Input):
    password: Password
    action: Literal["ExportReport", "Refund", "ManageVoice"]
    resource_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
