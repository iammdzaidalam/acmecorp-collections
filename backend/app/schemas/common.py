from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

CustomerId = Annotated[str, StringConstraints(pattern=r"^C\d{3}$")]
InvoiceNumber = Annotated[str, StringConstraints(pattern=r"^INV-\d{4}$")]
ObjectIdStr = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]


class RequestModel(BaseModel):
    """Request bodies reject unknown fields."""

    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)
