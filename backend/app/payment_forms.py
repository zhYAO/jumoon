"""Validated inputs shared by the employee form and Excel import."""
import base64
import binascii
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=160)]
Money = Annotated[Decimal, Field(gt=0,max_digits=18,decimal_places=2,allow_inf_nan=False)]
Currency = Literal["USD","CNY","EUR","GBP","JPY","HKD","SGD","AUD","CAD"]
Method = Literal["PayPal","Wise","Bank","Zelle"]


class FileData(BaseModel):
    name: Text
    content: str = Field(max_length=6990508, repr=False)

    def decoded(self):
        try:
            raw = base64.b64decode(self.content, validate=True)
        except (ValueError,binascii.Error):
            raise ValueError("文件内容无效")
        for prefix, mime, extensions in [(b"%PDF-", "application/pdf", (".pdf",)),
            (bytes.fromhex("89504e470d0a1a0a"), "image/png", (".png",)),
            (bytes.fromhex("ffd8ff"), "image/jpeg", (".jpg",".jpeg"))]:
            if len(raw)<=5*1024*1024 and raw.startswith(prefix) and self.name.lower().endswith(extensions):
                return raw,mime
        raise ValueError("请选择 5 MiB 以内的 PNG、JPG 或 PDF 文件")

    @model_validator(mode="after")
    def check(self):
        self.decoded()
        return self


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
    attachment: FileData | None = None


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
    receipt: FileData | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if self.action=="return" and not self.reason.strip():
            raise ValueError("请填写退回原因")
        if (self.action=="resubmit") != (self.payment is not None):
            raise ValueError("重提需要完整的付款资料")
        if (self.action=="pay") != (self.paidAt is not None) or (self.receipt and self.action!="pay"):
            raise ValueError("请核对付款登记资料")
        if self.paidAt and self.paidAt > datetime.now(self.paidAt.tzinfo):
            raise ValueError("付款完成时间不能晚于现在")
        return self


def digest(form: BaseModel) -> str:
    return sha256(form.model_dump_json().encode()).hexdigest()
