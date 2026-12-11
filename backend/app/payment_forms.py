"""Validated inputs shared by the employee form and Excel import."""
import json
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from pydantic_core import PydanticCustomError

Text = Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=160)]
Money = Annotated[Decimal, Field(gt=0,max_digits=18,decimal_places=2,allow_inf_nan=False)]
Currency = Literal["USD","CNY","EUR","GBP","JPY","HKD","SGD","AUD","CAD"]
Method = Literal["PayPal","Wise","Bank","Zelle"]
FILE_ERRORS = {
    "payment_file_content": "文件无法读取，请重新选择文件",
    "payment_file_format": "文件内容须与扩展名一致，并使用 PNG、JPG 或 PDF",
}


class PaymentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    projectId: int = Field(gt=0)
    creatorName: Text
    amount: Money
    currency: Currency
    method: Method
    payeeInfo: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)] = Field(repr=False)
    country: str = Field(default="",max_length=100)
    urgent: bool = False
    cooperationMonth: str = Field(default="",pattern=r"^(?:\d{4}-(?:0[1-9]|1[0-2]))?$")
    remark: str = Field(default="",max_length=1000)


class NewPayment(PaymentFields):
    requestId: UUID


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestId: UUID
    version: int = Field(gt=0)
    action: Literal["withdraw","resubmit","return","approve","pay"]
    reason: str = Field(default="",max_length=1000)
    payment: PaymentFields | None = None
    paidAt: AwareDatetime | None = None

    @field_validator("paidAt")
    @classmethod
    def check_paid_at(cls, paid_at):
        if paid_at is not None and paid_at > datetime.now(paid_at.tzinfo):
            raise PydanticCustomError("payment_time_future", "付款完成时间不能晚于现在")
        return paid_at

    @model_validator(mode="after")
    def check_fields(self):
        if self.action=="return" and not self.reason.strip():
            raise ValueError("请填写退回原因")
        if (self.action=="resubmit") != (self.payment is not None):
            raise ValueError("重提需要完整的付款资料")
        if self.action == "pay" and self.paidAt is None:
            raise PydanticCustomError("payment_time_required", "请选择付款完成时间")
        if self.action != "pay" and self.paidAt is not None:
            raise ValueError("请核对付款登记资料")
        return self


def validation_message(errors) -> str | None:
    for error in errors:
        location = tuple(error["loc"])
        error_type = error["type"]
        if error_type == "payment_time_required":
            return "付款完成时间：请选择日期和时间"
        if location == ("body", "paidAt"):
            if error_type == "payment_time_future":
                return "付款完成时间：不能晚于当前时间"
            return "付款完成时间：日期或时间格式无效"

        field = location[:-1] if location[-1:] in (("name",), ("content",)) else location
        if field == ("body", "receipt"):
            label = "付款凭证"
        elif field in (("body", "attachment"), ("body", "payment", "attachment")):
            label = "达人合作截图"
        else:
            continue
        return f"{label}：{FILE_ERRORS.get(error_type, '文件无效，请重新选择文件')}"
    return None


def parse_payload(model, payload):
    try:
        return model.model_validate_json(payload)
    except ValidationError as error:
        raise RequestValidationError([{**err, "loc": ("body", *err["loc"])}
                                      for err in error.errors(include_input=False)]) from error


def digest(form, file_meta):
    payload = [form.model_dump(mode="json"), file_meta]
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
