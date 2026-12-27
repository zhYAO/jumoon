"""Validated inputs shared by the employee form and Excel import."""
import base64
from datetime import date, datetime
from decimal import Decimal
from functools import cached_property
from hashlib import sha256
from io import BytesIO
from re import fullmatch
from typing import Annotated, Literal
from uuid import UUID

from PIL import Image
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.project_creators import CreatorName

Text = Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=160)]
Money = Annotated[Decimal, Field(gt=0,max_digits=18,decimal_places=2,allow_inf_nan=False)]
Currency = Literal["EUR","USD","CNY","MYR","GBP","VND","THB","AUD","CAD","HKD","MXN","SGD","JPY"]
Method = Literal["PayPal","Bank","Zelle","万里汇","支付宝","Wise"]
FILE_ERRORS = {
    "payment_file_content": "文件无法读取，请重新选择文件",
    "payment_file_format": "文件内容须与扩展名一致，并使用 PNG、JPG 或 PDF",
}


class FileData(BaseModel):
    name: Text
    content: str = Field(repr=False)

    @cached_property
    def decoded(self):
        try:
            raw = base64.b64decode(self.content, validate=True)
        except ValueError:
            raise PydanticCustomError("payment_file_content", FILE_ERRORS["payment_file_content"])
        for prefix, mime, extensions in [(b"%PDF-", "application/pdf", (".pdf",)),
            (bytes.fromhex("89504e470d0a1a0a"), "image/png", (".png",)),
            (bytes.fromhex("ffd8ff"), "image/jpeg", (".jpg",".jpeg"))]:
            if raw.startswith(prefix) and self.name.lower().endswith(extensions):
                return raw,mime
        raise PydanticCustomError("payment_file_format", FILE_ERRORS["payment_file_format"])

    @model_validator(mode="after")
    def check(self):
        self.decoded
        return self


def valid_screenshot(raw: bytes, mime: str) -> bool:
    kind = {"image/png": "PNG", "image/jpeg": "JPEG"}.get(mime)
    if not kind:
        return False
    try:
        with Image.open(BytesIO(raw), formats=(kind,)) as image:
            if kind == "JPEG":
                # JPEG verify() checks no scan data. Decode at reduced resolution when possible.
                image.draft("RGB", (512, 512))
                image.load()
            else:
                image.verify()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        return False
    return True


class CooperationImage(FileData):
    @model_validator(mode="after")
    def check(self):
        if not valid_screenshot(*self.decoded):
            raise PydanticCustomError("payment_file_format", "请上传有效的 PNG、JPG 或 JPEG 图片")
        return self


class PaymentRecord(BaseModel):
    """Fields common to a form submission and a historical workbook row."""
    model_config = ConfigDict(extra="forbid")
    projectId: int = Field(gt=0)
    creatorName: CreatorName
    payeeName: CreatorName
    amount: Money
    currency: Currency
    method: Method
    payeeInfo: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)] = Field(repr=False)
    country: str = Field(default="",max_length=100)
    urgent: bool = False
    cooperationDate: date | None = None
    cooperationCompletedDate: date | None = None
    remark: str = Field(default="",max_length=1000)

    @field_validator("cooperationDate", "cooperationCompletedDate", mode="before")
    @classmethod
    def calendar_day(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or not fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("请填写年、月、日")
        return value

    @model_validator(mode="after")
    def date_order(self):
        if self.cooperationDate and self.cooperationCompletedDate and self.cooperationCompletedDate < self.cooperationDate:
            raise PydanticCustomError("cooperation_date_order", "合作完成日期不能早于合作日期")
        return self


class WorkbookPayment(PaymentRecord):
    cooperationMonth: str = Field(default="",pattern=r"^(?:\d{4}-(?:0[1-9]|1[0-2]))?$")


class PaymentFields(PaymentRecord):
    # Resubmissions can reuse a stored screenshot for the same project and creator.
    attachment: CooperationImage | None = None


class NewPayment(PaymentFields):
    requestId: UUID
    attachment: CooperationImage


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestId: UUID
    version: int = Field(gt=0)
    action: Literal["withdraw","resubmit","return","approve","pay"]
    reason: str = Field(default="",max_length=1000)
    payment: PaymentFields | None = None
    paidAt: AwareDatetime | None = None
    receipt: FileData | None = None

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
        if self.action != "pay" and (self.paidAt is not None or self.receipt is not None):
            raise ValueError("请核对付款登记资料")
        return self


def validation_message(errors) -> str | None:
    for error in errors:
        location = tuple(error["loc"])
        error_type = error["type"]
        if error_type == "cooperation_date_order":
            return "合作完成日期不能早于合作日期"
        if location[-1:] in (("cooperationDate",), ("cooperationCompletedDate",)):
            return "请填写有效的合作日期和合作完成日期"
        if location[-1:] == ("payeeName",):
            return "请选择当前项目的收款人"
        if location[-1:] == ("creatorName",):
            return "请选择当前项目的达人"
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
            if error_type in ("missing", "model_attributes_type", "model_type"):
                return "请上传达人合作截图后再提交"
            if error_type == "payment_file_format":
                return "达人合作截图：请上传有效的 PNG、JPG 或 JPEG 图片"
            label = "达人合作截图"
        else:
            continue
        return f"{label}：{FILE_ERRORS.get(error_type, '文件无效，请重新选择文件')}"
    return None


def digest(form: BaseModel) -> str:
    return sha256(form.model_dump_json().encode()).hexdigest()
